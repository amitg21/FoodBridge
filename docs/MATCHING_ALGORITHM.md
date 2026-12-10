# FoodBridge — matching and allocation engine

This document preserves the historical request-driven design. The approved showcase uses direct reservations. Checkpoint 4 retains approximate straight-line distance for geographic discovery, with eligibility scoped by the approved roadmap. The historical scoring, offers, rematching and optimisation algorithms remain reference material. [Approved requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

## Purpose and boundaries
Maximize eligible surplus allocated, then prioritize reasonable proximity, recipient demand and urgency. The engine recommends quantities; only the database service may reserve or change state. It is not a food-safety assessor or a guarantee of feasible transport. Work with synthetic fixtures until approved real pilot. No external dataset or AI required.

## Domain input
Donation: UUID, verified donor, category, available integer servings, valid coordinates, preparation and collection deadline, storage requirements, handling declaration, allergen declaration and attestation. Request: UUID, verified recipient, outstanding demand, available capacity, coordinates, accepted categories, supported storage, excluded allergens, urgency, availability interval, max distance and lifecycle. Inject UTC `now`; no reading system clock in pure functions. Snapshot includes algorithm version, config and deterministic order. Use outstanding capacity after reservations and completions, not original quantities. See DATABASE.md.

## 1. Hard eligibility rules

A donation with unknown preparation time is ineligible for future automatic matching. Use a structured missing-preparation reason and stop before scoring. Creation time and attestation time are never substitutes for preparation time. An owner can supply a known time through a freshly attested edit, subject to the existing state and time checks.
For new offers, reject with a structured reason if either org is unverified or inactive, listing/request is not OPEN, available supply or effective demand is zero, coordinates or metadata are missing or invalid, donor attestation is absent, allergens are unknown or intersect excluded allergens, category or storage is incompatible, current time >= donor deadline or recipient availability end, or there is no overlap between `[now, collection_deadline)` and `[availability_start, availability_end)`. Reject if straight-line distance exceeds recipient max distance. Do not infer road ETA or actual safety from a distance cutoff. For later routing/collector phase, check explicit travel/handling/capacity constraints with valid road estimates before confirming route feasibility; if unavailable, label unknown and require authorized review. Skip recipients who rejected the same donation during its current lifecycle to avoid offer loops. Candidate scores are never computed for failed mandatory conditions. Acceptance uses the eligibility and reservation checks in section 5.

## 2. Haversine distance (MVP)
For latitude/longitude radians, `a = sin²(dlat/2) + cos(lat1)*cos(lat2)*sin²(dlon/2)`; clamp a to [0,1]; `distance_km = 2*6371.0088*asin(sqrt(a))`. Validate lat [-90,90], lon [-180,180]. Label STRAIGHT_LINE, not road distance or ETA. Unit test identical coordinates, symmetry, invalid input, near antipodes. Optional road metrics in separate logistics adapter, do not silently mix units or change scoring version.

## 3. Weighted scoring (initial version greedy-v1)
Let S = donation available servings at snapshot; Q = outstanding request demand (before capacity cap); C = outstanding request capacity; d = distance; M = configured request maximum distance (>0). Each factor within [0,1]:
- D = clamp(1 - d/M, 0, 1)
- U = LOW 0.25, MEDIUM 0.60, HIGH 1.00 (self-reported operational urgency, not medical assessment)
- R = min(Q/S, 1)
- C_fit = min(C/S, 1)
- Score = 100*(0.30*D + 0.30*U + 0.25*R + 0.15*C_fit)
Config weights finite, nonnegative, sum >0; normalize to sum 1. Record version and each component. Heuristic weights are illustrative, not empirically validated. Compare on same snapshot. Store score rounded to 6 decimals and use same rounding before ordering. Tie-break descending score, then ascending distance (rounded to 6 decimals), request creation time, then ID. Do not score zero supply or demand. Distance suitability uses per-request radius; assess potential bias in benchmarks and document limitations.

## 4. Greedy split
```text
function plan(donation, requests, now, config):
    candidates = filter_eligible(donation, requests, now)
    score every candidate from original snapshot
    sort by deterministic score/tie-break
    remaining = donation.available
    for request in candidates:
        q = min(remaining, request.outstanding_demand, request.outstanding_capacity)
        if q > 0:
            append proposed allocation(request.id, q, score, breakdown)
            remaining -= q
        if remaining == 0: break
    return proposals, remaining, rejection_reasons
```
Time O(n log n) for n requests with bounded-size metadata, space O(n). For batches, process donations by deadline then creation timestamp then ID; update in-memory remaining demand after each planned allocation. Greedy is not globally optimal. Example: supply 150; scores A 94, B 85, C 72; effective demands 60, 80, 45; allocate 60/80/10, remaining 0. If B rejects, its 80 reservation releases; C has 35 outstanding, so at most 35 additional to C and 45 remains absent other eligible candidates. Scores in example are illustrative, not derived from coordinates.

## 5. Transaction and offer lifecycle
Proposals cannot be trusted without rechecking in transaction. Lock donation, request, allocation rows as in DATABASE.md; re-read balances and eligibility; recalculate if snapshot stale, skip zero amount. Create OFFERED and reserve both quantities. Suggested offer TTL 10 minutes, bounded by donor deadline and recipient availability end; configurable.

Acceptance uses the same lock order. Recheck recipient authorization, offer state and expiry, current eligibility and the existing reservation on both donation and request. Use the reservation to satisfy the quantity check even when unreserved supply or effective demand is zero. Transition to ACCEPTED without changing reserved or completed counters or rescoring the offer. Retries cannot create another reservation or acceptance. In P3.4, reserve the entire available donation in a single offer in a MySQL test. Assert zero unreserved servings before acceptance, a successful transition, unchanged reserved and completed counters on both resources, and the same outcome on an idempotent retry.

Cancellation/rejection/expiry before collection releases quantities once and triggers rematch after commit (bounded retry, exclude rejected pairs; no infinite loops). Post-pickup exceptions never auto-rematch. Direct completion or verified delivery moves reserved -> completed once. Expiry worker and on-request checks share one idempotent service. OTP code validity is bounded by applicable handover rules. After collection, exceptions require review and expired food must remain unavailable.

## 6. Batch optimizer (V3 only)
Bipartite min-cost max-flow: source -> donation nodes with available supply capacities; donation -> eligible request edges with capacity min(supply,effective demand) and integer cost `round(1000*(1-score/100))`; request -> sink with effective remaining demand. All costs nonnegative initially, residual reverse edges handled by solver. Maximize total feasible servings first, then minimize total per-serving cost. Deterministic stable ordering of nodes/edges; tie-break via solver ordering and document if platform dependent. Use tested local solver library or documented implementation; no need for C++ unless benchmark justifies it. Only model divisible servings and independent request windows; shared collector routes, vehicle constraints, food handling timelines and cross-request shared capacities are not solved by this graph. Do not label it optimal real-world logistics. Keep solver in simulation until transaction integration and real constraints reviewed.

Example counterexample: donors A/B each supply 10; recipients X/Y each demand 10; A eligible for X and Y, B eligible only for X. Greedy A->X may leave B unmatched (10 allocated); global solver A->Y and B->X allocates 20. Build as regression fixture with costs making A prefer X.

## 7. Logistics (separate from allocation)
Route adapter returns road distance and duration only if provider result valid. Cache keyed by coordinates/profile with appropriate TTL and provider terms. On outage report approximate straight-line distance, no invented ETA. Nearest-neighbor multi-stop ordering is a baseline, with pickup precedence, explicit capacity and time windows. If constraints cannot be verified, return unverified/partial proposal and require review. No live tracking in MVP; avoid retaining unnecessary precise data.

## 8. Simulation, metrics and tests
Seed Python local random generator, generate fictional verified/unverified orgs, coordinates within configurable synthetic bounding box, integer supply/demand, compatibility and deadlines from fixed demo clock. Version generator, store config/seed; identical immutable snapshots for first-come-first-served (request timestamp), nearest (distance), greedy (score), graph solver. All algorithms apply same eligibility and capacity rules. Reset state between runs. Cap graph size/operations and use offline fixtures; no real push or live writes.

Metrics: allocated/supply (if supply>0), allocated/total requested demand (if demand>0), total unallocated supply, count allocation edges used, sum(q*d) serving-km proxy and optional mean proxy per serving (not actual vehicle mileage), elapsed algorithm wall time via monotonic timer. Report zero denominator as N/A. Record hardware/software, seed, scenario size and algorithm version; multiple seeds/repeats with median runtime. Distinguish proposed, reserved and completed; simulation allocation is not actual food saved.

Required tests: all eligibility rejection reasons; zero supply/demand, exact match, partial supply, multiple requests, capacity limit, invalid config, tie ordering, deadline boundary, duplicate reservation race, replay/expiry/rematch, no eligible pair, solver counterexample, solver flow conservation and capacity invariants, same seed reproducibility, live data unchanged. Property tests should assert no allocation to ineligible edges, total never exceeds supply/demand/capacity, and max-flow allocates at least as much as greedy for the same modeled graph. No fabricated benchmarks.

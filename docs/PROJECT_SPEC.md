# FoodBridge — product requirements

## Approved product vision

**Bridging surplus and need.** FoodBridge connects households and other donors with nearby verified recipient organisations for simulated pickup of fictional surplus food. A donation can include several food items and an optional photo. One recipient organisation reserves and collects the whole donation, then confirms the pickup with a donor-issued code. [Active roadmap](../ROADMAP.md#active-roadmap--direct-pickup-showcase) · [Requirements traceability matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

| Area | Active requirement |
| --- | --- |
| Identity and compatibility | Maintain organisation-scoped authentication, onboarding and membership. Donor owners can post after creating their donor profile and confirming their location on the map. Donor screens omit verification badges and approval prompts. Administrators approve recipient organisations before they can browse and reserve. Account suspensions still apply. Preserve historical request and declared-donation data and archive their superseded write contracts. |
| Listings and reservations | The form accepts 1-10 named food items with optional meal types, an optional photo and one deadline. It uses the donor's saved location for pickup. One verified recipient owner reserves the whole donation. Before the deadline, cancellation releases it once. Earlier donations retain their saved pickup place, and the first reservation freezes the contents and pickup destination. Donations shows available and reserved listings. History shows completed, expired, cancelled and archived listings. |
| Handover | The donor owner issues a short-lived in-app OTP for the assigned pickup. The recipient owner verifies it with current authorisation. Limit attempts across reissues and consume the OTP, complete the reservation and close the donation in one transaction. Account-isolated mobile memory retains a valid code subject to fresh server confirmation. |
| Geography | Donors discover nearby verified recipients who opt in to sharing their approximate area. Verified recipients discover nearby eligible donations. Both roles save one location by searching a place or placing a pin on the map. Use the saved location as the discovery origin. The map and list share coarse server results, and the list remains available during a map outage. An authorised active pickup discloses its immutable destination. [Current location contract](API.md#search-and-movable-pickup-pins) |
| Final showcase | Provide organisation-scoped Home dashboards with committed pickup counts and active work, consistent emerald branding, accessible navigation and a reproducible Android walkthrough. The accepted `v0.4.0` source release uses Expo Go. The planned Railway-hosted showcase and signed APK have their own acceptance criteria. [Hosted Android plan](ANDROID_APK_HOSTED_PLAN.md) |

### Approved finished screen inventory

| Area | Donor | Recipient |
| --- | --- | --- |
| Home | Listing and pickup summaries, confirmed statistics, and shortcuts to post/manage food and discover verified organisations. | Pickup summaries, confirmed statistics, and shortcuts to Browse and Pickups. |
| Listings and discovery | Donations and History, multi-item post/edit form, listing details and pickup status, and coarse nearby recipient results. | Browse map and list with distance and an optional category matched by all food items, listing details, whole-donation reservation and recovery. |
| Handover | Scoped active reservation detail, OTP issue and reissue, and terminal history. | Active pickups and history, cancellation and recovery, private details and directions, OTP entry and completion outcome. |
| Account | Welcome, registration, sign-in, donor setup, Profile with editable contact details, Location with map search and pin selection, and sign-out. | Same account screens, plus recipient verification status and review prompts. |

In Checkpoint 5, Home becomes the default authenticated root. Donor tabs are **Home, Donations, History, Profile**. Recipient tabs are **Home, Browse, Pickups, Profile**. Checkpoints 3 and 4 keep the accepted navigation.

### Release boundary and evidence

Use fictional accounts, organisations and locations. The `v0.4.0` showcase was accepted on the local backend. The separate hosted portfolio demonstration supports donor and recipient self-registration with abuse protections, recipient approval and administrator creation through a restricted CLI. Real collection, real-world food safety or impact claims, continuous tracking, public home addresses, payments, event surplus prediction, QR or SMS handover, and mandatory external datasets or paid services are outside that scope. Request-driven demand forms, offers, automatic allocation and rematching were superseded by direct pickup. Collector logistics, advanced simulations, notification inbox and push, and a full administrator dashboard stay deferred beyond the showcase. [Railway runbook](RAILWAY_DEPLOYMENT.md)

Final release acceptance must trace the relevant matrix rows to evidence. On Android 13, post three items in one donation, demonstrate both discovery views, reserve from one recipient, and check that a second recipient cannot reserve it. Confirm the pickup once with OTP and reconcile Home counts with committed MySQL rows. Verify that the list remains usable during a map outage. Preserve the recorded Checkpoints 1–4 acceptance. [Requirements traceability matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

## Historical product specification

The original requirements, release gates and scenarios below are retained as history. Their disposition is documented in the approved traceability matrix.

## Product definition
Tagline: Bridging surplus and need. FoodBridge helps verified food donors offer surplus food to recipient organizations, allocate available servings intelligently, coordinate collection and record confirmed handovers. Android first, cross-platform architecture. No required outside dataset. Prototype works with synthetic organizations and self-entered coordinates; actual food rescue depends on participating organizations and authorized operations.

## Personas and permissions
| Role | Can do | Cannot do |
|---|---|---|
| Donor | Manage own organization/location, create own donations, see allocations, issue direct/pickup OTP, cancel uncollected allocations | View other donors' private listings, accept for recipients, self-verify |
| Recipient | Manage own requests, accept/reject/cancel own offers, see assigned pickup details, verify direct OTP or issue delivery OTP | Alter donor supply, see unrelated addresses, self-verify |
| Collector (later) | View/accept own assigned task, update permitted collection states, verify pickup/delivery OTP | Browse all donors, approve orgs, alter allocated quantity |
| Admin | Verify organizations, assign collectors, resolve exceptions, review audit data, run synthetic simulations | Bypass OTP completion or modify confirmed history without explicit audited correction design |

Users have one primary role in MVP; organization memberships scope resource access. Admin/collector accounts are provisioned/approved by an admin; no self-elevation. Verified organizations only may publish active donation or request records. Use fictional organization names, coordinates and identities while developing.

## Functional requirements
- FR01 Identity: normalized unique email, password-based login, session refresh/logout, role and organization scope. Pending users can update onboarding profile but cannot transact.
- FR02 Donor listing: food name, category, total integer servings, preparation timestamp, storage/handling declaration, allergens or explicit unknown, pickup location, collection deadline, donor attestation and status. Optional image later; never use image analysis to certify safety. Only editable before reservation or through explicit cancellation.
- FR03 Recipient request: desired integer servings, urgency low/medium/high, accepted categories, storage capability, known allergen restrictions, collection capacity, location, availability window, maximum acceptable approximate distance, status. One active request per organization/location in MVP to prevent duplicated capacity accounting; later shared capacity modeled explicitly.
- FR04 Matching: exclude ineligible pairs first and score eligible candidates using configurable normalized factors. Allocate partial quantities and create time-limited offers that reserve supply and demand. Disclose reasons and distance approximation. Acceptance checks current eligibility and the existing reservation with no additional unreserved quantity required. Rejection, expiry or cancellation before pickup releases the reservation and triggers bounded rematching.
- FR05 Direct handover: accepted allocation; donor displays six-digit in-app OTP, authorized recipient enters it; correct unexpired code atomically completes allocation. No SMS, QR, real payment or third-party verification dependency. Failed attempts rate limited; completed allocation cannot be replayed.
- FR06 Collection (later): admin assigns authorized collector to accepted allocation; separate pickup and delivery confirmations; post-pickup exceptions reviewed by admin. Route estimates advisory. Never require a person to visit an unsafe location or collect food when procedures are uncertain.
- FR07 Notifications: the MVP includes a FastAPI/MySQL inbox for donation offers, allocation acceptance, cancellation, expiry and completion. Users can mark their own notifications read or unread. The inbox uses no external notification service. Optional remote push through Expo Push is Phase 6, with sensitive details excluded from push payloads.
- FR08 Impact: completed allocation count and completed servings; no claim of unique people fed, actual waste avoided or emissions without supporting data. Distinguish allocation vs completion and live vs synthetic.
- FR09 Simulation: deterministic seed, configurable counts, synthetic constraints and locations; same matching logic, separate persistence/in-memory fixtures, no real notifications. Compare baseline, greedy and graph optimizer. Show results with seed/config/version and synthetic label.
- FR10 Admin: verify/disable organization, approve collector, view authorized audit and exception queue. Disable prevents new transactions; active handovers reviewed rather than blindly cancelled.

## Screen inventory
Common: welcome, login/register, profile, pending verification, notifications, settings, help and error/offline states. Donor: home, create/edit donation, active listings, details with allocation status, OTP issue/display, history/impact. Recipient: home, demand form, offer inbox/details, accept/reject, pickup details, OTP verification, history. Collector (later): assigned tasks, task detail, map/route, pickup and delivery verification. Admin: verification queue, monitoring, exception review, collector assignment, simulation and benchmark report. One app, role-specific navigation.

## Primary use case and edge cases
Synthetic caterer posts 150 servings. Verified recipient A requests 60, B 80, C 45. Assuming all eligible with capacity matching demand and A>B>C scores, greedy offers 60/80/10. B rejects before pickup; its 80 is released; C can receive up to 35 more if request and capacity still valid; remainder stays available if no other eligible recipients. Offer expiry and donor cancellation follow same release rules. OTP completion increments only completed quantity; offered/reserved food is not counted as rescued.

## Safety, privacy and accessibility
FoodBridge stores declarations and rejects unknown/incompatible information conservatively; it cannot determine actual food safety. Real pilot needs appropriate food-handling procedures, verification, local regulatory review, and adult authorized collection partners. No real personal data or real food collection during development. Do not expose precise pickup coordinates to unassigned users. Collect minimum data, allow permission denial and manual coordinates, redact logs, use HTTPS outside local testing, and secure secrets. Provide readable text, labels, touch targets, loading/empty/error states and offline read-only display. Use plain-language reasons for ineligibility; do not represent urgency as a medical determination.

## Release scope
MVP (Gate 4): FR01–05, the FR07 in-app inbox and FR08 confirmed impact. V2: FR06 collection, maps and routing, plus the optional Expo Push portion of FR07. V3: FR09 advanced optimization, benchmarks, polished analytics, APK and docs. No event prediction or historic event datasets, QR/SMS OTP, compulsory AI, payments, or mandatory external NGO/event data.

## Success criteria
A clean local setup runs on Windows and a physical Android 13 device. Synthetic organizations create supply and demand, receive a feasible split, reject an offer and rematch, finish via OTP, and view accurate confirmed counts. Donor and recipient inboxes display relevant offer and allocation updates with persistent read/unread state. No negative balances, replayed confirmation, or cross-org data disclosure. Matching, OTP and the inbox work without external services. Benchmark results are measured and reproducible; real impact is not implied.

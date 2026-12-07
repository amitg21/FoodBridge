# FoodBridge — development roadmap

## How to use
Work through one task ID at a time with Codex. A phase is complete only after its gate passes. Suggested schedule: 6–8 weeks part-time, not a deadline. Prefer a complete MVP over partial advanced features. Checkboxes reflect the user's reported setup at kit creation, not independently executed tests.

## Phase 0 — Foundation (week 1)
- [x] P0.1 Install Git, VS Code, Node/npm/npx, Python/pip, Java 17 and Android SDK/ADB. Verify JAVA_HOME and ANDROID_HOME. User supplied successful command outputs.
- [x] P0.2 Configure native MySQL. The service is running and port 3306 is reachable. See P0.7 for authenticated verification.
- [x] P0.3 Create and clone FoodBridge GitHub repository; verify clean main and origin.
- [x] P0.4 Add the starter kit and review docs on `develop`. Verified all 10 starter files, preserved the original README content, found no matches in a targeted Git history scan for credentials, and checked the local mobile tools. Initial testing uses Expo Go on the physical Android 13 phone. Native integrations will use custom Android development builds.
- [x] P0.5 Scaffold the Expo TypeScript/Expo Router app in `mobile/` with a theme, welcome screen and committed lockfile. TypeScript and lint checks passed. The user confirmed that Expo Go for SDK 58 on a physical Android 13 phone displayed the FoodBridge name, “Bridging surplus and need.” tagline and emerald branding correctly.
- [x] P0.6 Scaffold FastAPI in `backend/`, create `.venv` with the Python launcher and pin runtime and development dependencies. Verified on Windows with CPython 3.14.6. Uvicorn started with DB credentials, JWT and OTP secrets unset, and `/api/v1/health` returned HTTP 200 with `{"status":"ok"}`. Pytest, Ruff lint and formatting, and `pip check` passed.
- [x] P0.7 Verify the local MySQL and Alembic setup and add `/api/v1/ready`. On 2026-11-27, CPython 3.14.6 and PyMySQL authenticated to MySQL 26.10.0 with dedicated development and test accounts. Both schemas used `utf8mb4` and InnoDB and were at Alembic `0001 (head)` before and after the suite. The initial upgrade on the empty test schema was confirmed during manual setup. All 17 tests, `pip check`, and Ruff lint and formatting passed. Live readiness returned 200 with MySQL reachable and 503 with an unavailable database port. Liveness returned 200 in both cases.
- [x] P0.8 Add the typed mobile API client, development connection panel and Windows launch instructions. On 2026-11-29, the user confirmed physical Android 13 verification in Expo Go over USB `adb reverse`. With FastAPI running, the phone showed Connected and Ready. With FastAPI stopped, it showed Unreachable and Not checked. Restarting FastAPI restored Connected and Ready. USB forwarded only the API and Metro ports. The phone used only the public API URL.
- [x] P0.9 Verify reproducible Windows setup and document lint, type and test commands. A clean npm install, mobile TypeScript and ESLint checks, 8 mobile tests, 17 backend tests including MySQL integration, Ruff lint and formatting, and `pip check` passed. Development and release Android bundles exported successfully. Local secrets and generated files remained ignored.

**Gate 0 complete (2026-11-29).** The physical Android 13 app reached FastAPI and reported MySQL readiness over USB. The device outage and recovery checks and the full Phase 0 regression passed. Stop here before auth.

## Phase 1 — Identity and authorization (week 1–2)
- [x] P1.1 Migrate user, org, membership, `locations`, refresh session and audit tables. Create `locations` once for reuse in Phase 2. Enforce unique normalized email and role rules. Verified on 2026-11-30. The dedicated migration account applied revision `0002` to `foodbridge_dev` and confirmed `0002 (head)`. All 47 backend tests passed, including the upgrade, repeat upgrade, downgrade and re-upgrade cycles in the disposable MySQL test schema, schema comparison, identity constraints, runtime grants, liveness and readiness. Ruff lint and formatting and `pip check` passed.
- [x] P1.2 Register, log in, refresh, log out and read the current user with Argon2id, signed expiring access tokens and rotated, hashed refresh tokens. Require a JWT secret and reject invalid or disabled accounts. Verified on 2026-12-01. The local Windows run passed all 88 backend tests, including MySQL rotation, replay and concurrency tests. Live health and readiness returned HTTP 200. The review session passed 40 focused tests, Ruff lint and formatting, and `pip check`. P1.2 adds no migration. The live test suite verified the test schema at `0002`, and development was last verified at `0002` in P1.1. The review session's fresh loopback queries were blocked by Windows socket permissions.
- [x] P1.3 Create organization profile and admin verification, including persistence for verification idempotency. Seed a synthetic admin only through the documented local CLI. Enforce organization and role guards in API. Verified on 2026-12-02. The local Windows run passed all 115 backend tests, confirmed both schemas at `0003 (head)` after the dedicated development migration, and received HTTP 200 from live health and readiness. The review session passed 54 focused tests, Ruff lint and formatting, and `pip check`.
- [x] P1.4 Mobile auth routes, registration, secure token storage, session restoration and logout, with organisation onboarding and verification status. On 2026-12-02, Amit confirmed the full local backend regression and the physical Android 13 acceptance checklist passed. The review session passed 23 mobile tests, TypeScript, ESLint, 54 focused backend tests, Ruff lint and formatting, and the targeted credential scan. Android development and release bundle exports passed.
- [x] P1.5 Test role escalation, cross-organisation access, token expiry, invalid tokens, revoked sessions and organisation verification. Verification versions reject stale decisions even when the status returns to its earlier value. The accepted Windows baseline is 126 backend tests in 5.47 seconds, 28 mobile tests, both schemas at `0004 (head)`, and live health and readiness HTTP 200. The critical `cross-spawn` advisory was resolved. Remaining moderate tooling advisories require compatible upstream remediation and a renewed security assessment before public deployment.

**Gate 1 complete (2026-12-03). Phase 1 complete.** Amit confirmed all Windows PowerShell 5.1 API checks and physical Android 13 checks. Both synthetic organisations were verified, stale and unauthorized requests returned the expected errors, and session restoration, logout, protected navigation and backend outage recovery passed. See the [Gate 1 acceptance record](docs/GATE_1_ACCEPTANCE.md#accepted-result-2026-12-03).

## Phase 2 — Supply and demand (week 2)
- [x] P2.1 Add donation, food handling and recipient request tables, typed validation and audit contracts. Use integer servings, UTC deadlines and foreign keys to the `locations` table created in P1.1. Accepted on 2026-12-05. Both MySQL schemas reached `0005`. Pre- and post-migration counts and checksums matched across all seven Phase 1 tables, preserving 66 records. The local run passed 325 backend tests, 28 mobile tests and the physical Android 13 regression smoke test. See the [acceptance record](docs/P2_1_DEVELOPMENT_MIGRATION.md#accepted-result-2026-12-05).
- [x] P2.2 Donation create, list, detail, edit and cancel APIs. Accepted on 2026-12-05. Transactional ownership and attestation checks, private read projections and exact receipt replay passed local verification. The edit guard requires zero reserved and completed servings. Phase 3 will extend the guard to prior reservations. The local run passed 420 backend tests, 28 mobile tests and all four live API smoke groups. See the [acceptance record](docs/P2_2_DONATION_ACCEPTANCE.md#accepted-result-2026-12-05).
- [x] P2.3 Recipient request create, list, detail, edit and cancel APIs. Accepted on 2026-12-06. The user confirmed the full local backend and mobile regressions and Alembic checks passed. The live smoke test passed all four check groups, including location and OPEN-slot enforcement, exact decimal responses and immutable receipt replay. [Acceptance record](docs/P2_3_REQUEST_ACCEPTANCE.md#accepted-result-2026-12-06)
- [ ] P2.4 Mobile forms, dashboards, history, loading/empty/error states; exact pickup location visible only to authorized assigned participants.
  - [x] P2.4a Owned location discovery API. Accepted on 2026-12-06 after 644 backend tests, 28 mobile tests and three live loopback smoke groups passed. The list exposes only IDs and labels within the caller's organisation. [Acceptance record](docs/P2_4A_LOCATION_ACCEPTANCE.md#accepted-result-2026-12-06)
  - [x] P2.4b Typed mobile clients, form validation, organisation-scoped queries and safe mutation recovery. Accepted on 2026-12-07 after 75 mobile tests and the production operation-key check in Expo Go on physical Android 13 passed. [Acceptance record](docs/P2_4B_MOBILE_FOUNDATIONS.md#accepted-result-2026-12-07)
- [ ] P2.5 Expiry sweep plus request-time expiry checks; no listing eligible past deadline. Test invalid, expired, cross-org and duplicate requests.

**Gate 2:** Verified synthetic organizations create and manage valid listings/requests; no matching or external maps needed yet.

## Phase 3 — Matching and rematching (week 3)
- [ ] P3.1 Implement pure eligibility filter + deterministic Haversine and scoring; unit tests for each rejection reason and tie-break.
- [ ] P3.2 Implement greedy single-donation split across requests; respect demand and capacity. Return proposed offers and explain score components.
- [ ] P3.3 Persist offers and reserve quantities atomically under locks; use idempotency, expiry and consistent transaction order. Test concurrent creation and acceptance against MySQL.
- [ ] P3.4 Add recipient offer list and accept/reject/cancel flows. Accept under lock after validating current eligibility and the existing reservation. Test on MySQL that an eligible offer reserving the entire available donation balance accepts successfully at zero unreserved servings, leaves reserved/completed counters unchanged and cannot be counted twice on retry. Release eligible uncollected reservations and rematch after commit. Bound retry loops and exclude previously rejected recipients for that donation.
- [ ] P3.5 Add donor allocation details and recipient offer screen, showing only authorized details. Add expiry worker/sweep and tests for split, no match, double acceptance and cancellation.

**Gate 3:** 150 synthetic servings can be split across multiple eligible requests; supply/demand never oversubscribed; cancellation yields a fresh eligible offer when possible.

## Phase 4 — Handover and MVP release (week 4)
- [ ] P4.1 Implement guarded allocation state machine and status history. Direct recipient pickup for MVP; no collector dependency.
- [ ] P4.2 Create in-app OTP issue/verify with secure random six digits, HMAC digest, short expiry, attempts, role separation and atomic completion. Require the OTP HMAC secret when introducing handover verification. No SMS or QR. Reissue invalidates prior code without bypassing rate limits.
- [ ] P4.3 Mobile handover screens; donor displays OTP and recipient enters it; handle expired/wrong/locked code and duplicate network retries.
- [ ] P4.4 Confirmed impact counters from completed allocations only; synthetic records clearly marked. Add authorization, replay and completion-idempotency tests.
- [ ] P4.6 Add the minimal FastAPI/MySQL notification inbox with read/unread controls. Persist deduplicated notifications for donation offers, acceptance, cancellation, expiry and completion with their state changes. Cover ownership, rollback and retries in tests.
- [ ] P4.5 After P4.6, run the manual Android end-to-end smoke test and regression tests. Document limitations and tag an MVP milestone after user review.

**Gate 4 (MVP):** On the physical phone, a simulated donor-to-recipient transaction completes through OTP and counts exactly once. The appropriate donor and recipient inboxes show donation offers, acceptance, cancellation, expiry and completion across the smoke scenarios. Users can mark their own notifications read and unread, and the state persists after reload. The demo runs with FastAPI and MySQL and requires no maps, external notification service or real organizations.

## Phase 5 — Collection logistics (week 5)
- [ ] P5.1 Add optional location permission/manual coordinates, interactive map with suitable licensed tile provider, attribution and list fallback.
- [ ] P5.2 Add backend routing adapter, timeouts, cache, quotas, mocked tests and approximate Haversine fallback clearly labeled (not road travel time).
- [ ] P5.3 Add authorized adult collector role, admin assignment to accepted allocation and collection task lifecycle. Verify collector cannot browse private addresses.
- [ ] P5.4 Separate pickup and delivery OTPs; donor issues pickup code for collector; recipient issues delivery code for collector. Pickup does not complete donation. Post-pickup cancellation/expiry goes to admin exception review, not automatic rematching.
- [ ] P5.5 Implement route ordering for multiple assigned stops (nearest-neighbor baseline; enforce pickup before delivery and explicit time/capacity constraints). Distinguish unverified estimates from feasible routes. No claim of globally optimal routes.
- [ ] P5.6 Test Android development build, denial of location permission, routing outage, incomplete route and double assignment.

**Gate 5:** Simulated collector flow works; optional integrations fail gracefully and direct handover still works.

## Phase 6 — Optional remote push (week 5–6)
- [ ] P6.1 Define which committed inbox events are eligible for optional remote push and map them to payloads without sensitive content.
- [ ] P6.2 Add optional Expo push token registration/revocation, permission prompt, backend dispatch after commit, retry and invalid-token handling. No exact address or OTP in push payloads.
- [ ] P6.3 Test Expo Push on the physical Android development build. Verify the inbox still works with push disabled or unavailable.

**Gate 6:** When explicitly enabled and configured, eligible events reach the physical Android development build through Expo Push. Disabled or unavailable push leaves the MVP inbox and core transactions working.

## Phase 7 — Simulation and algorithm benchmarking (week 6–7)
- [ ] P7.1 Seed deterministic fictional scenarios with supply, demand, constraints, coordinates, deadlines and capacity; no external data. Separate test/simulation DB or in-memory runs.
- [ ] P7.2 Implement first-come-first-served and nearest-recipient baselines with same eligibility and capacities.
- [ ] P7.3 Add min-cost max-flow solver for a batch of divisible servings; validate against small exact fixtures and invariants. Keep greedy live default until verified.
- [ ] P7.4 Benchmark all four algorithms using identical scenario snapshots and several fixed seeds; report allocation rate, demand fulfillment, weighted distance proxy and runtime with environment/seed.
- [ ] P7.5 Add admin simulation results screen; ensure live tables, addresses, OTPs and real push dispatch are untouched.

**Gate 7:** Re-running same seed gives same input and deterministic allocation (runtime varies). No fabricated performance claims; results explicitly synthetic.

## Phase 8 — Analytics and polish (week 7)
- [ ] P8.1 Add role-scoped impact dashboard, completed servings/allocations, cancellation/expiry, demand fulfillment and allocation rate with clear denominators.
- [ ] P8.2 Polish the emerald UI with custom branding and an app logo, stronger typography and hierarchy, role-specific dashboards, consistent icons and reusable components, semantic verification indicators, and bottom navigation where appropriate. Improve loading, empty and error states, add dark mode and subtle animations, and validate responsive layouts, accessible labels, keyboard behavior and touch targets. Include offline read-only caching and optional Hindi localization if time permits.
- [ ] P8.3 Demo story: fictional 200-serving donation, multi-recipient split, cancellation, rematch, OTP completion, benchmark chart.

Keep the emerald theme and shared components during development. Fix functional layout, scrolling, and accessibility defects as they arise.

**Gate 8:** UI clear on physical Android 13, analytics match DB fixtures, demo can be reset safely.

## Phase 9 — Release and portfolio (week 8)
- [ ] P9.1 Review security, privacy, migrations, transaction invariants, secrets, dependency risks and regression tests.
- [ ] P9.2 CI: backend lint/tests (including separate MySQL integration environment), mobile type/lint checks; document exact commands. Optional Docker/remote hosting only if useful and explicitly approved.
- [ ] P9.3 Build installable Android demo APK locally or via approved EAS build; document signing and versioning; test on phone. Do not commit credentials or signing keys.
- [ ] P9.4 Update README, screenshots, architecture, setup steps, measured benchmark report, limitations and demo video. Do not claim real impact based on simulation.
- [ ] P9.5 Review stable release, tag and merge only with user approval. Public repository or cloud release is optional.

**Gate 9:** Reproducible synthetic demonstration, documented test results, installable APK, no secrets or real personal data; real-world pilot remains a separate decision.

## Reusable Codex task prompt
Read AGENTS.md, ROADMAP.md and relevant docs. Implement only task <ID>. Inspect current code and branch first. State a short plan and acceptance criteria. Make minimal changes, add tests, run available checks, update docs, and mark the task complete only when verified. Report changed files, actual results, blockers and next suggested task. Do not proceed automatically, push, merge, install system software or change architecture without approval.

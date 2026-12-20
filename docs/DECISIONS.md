# FoodBridge — architectural decision log

## D5 Android map provider

On 2026-12-19, the owner approved MapLibre React Native `11.5.2` with OpenFreeMap's Liberty basemap for the signed Android APK. The isolated Windows build passed physical Android 13 tests for map loading, attribution, post-search gestures, pin placement and dragging, and discovery marker selection. OpenFreeMap serves public tiles without account or billing setup and offers the service as-is. This fits the synthetic portfolio showcase. Preserve the existing Expo Go source walkthrough, Photon place search and external pickup directions. This decision covers matrix rows **4, 8–11, 30, 34 and 37**. [D5 map trial](RAILWAY_DEPLOYMENT.md#d5-isolated-map-trial-2026-12-19) · [OpenFreeMap terms](https://openfreemap.org/tos/)

## Source release and hosted Android scope

`v0.4.0` records the accepted Checkpoint 5 source release on `main`. The Railway portfolio showcase allows donor and recipient self-registration, with recipient approval and restricted administrator provisioning. Public authentication quotas are shared across the one worker and independent of forwarded IP claims. The isolated `foodbridge_showcase` schema uses separate runtime and migration identities. Hosted cleanup runs in response to authenticated activity so both services can sleep. D4 closed on Trial after hosted workflow and API redeploy verification. The recurring Free transition and signed device acceptance are pending. This follows matrix rows **2-4, 35-37**. [Checkpoint 5 acceptance](SHOWCASE_CHECKPOINT_5.md) · [D4 acceptance](RAILWAY_DEPLOYMENT.md#d4-acceptance-on-railway-trial) · [Hosted Android plan](ANDROID_APK_HOSTED_PLAN.md)

## D3 local closure and Railway verification

The owner confirmed 740 backend and 143 mobile tests on the Windows stack, with both the local test database and source head at `0013`. Keep the Expo pins for this baseline. The newly published minimatch advisory is tracked for a separate approved mobile dependency update before the APK build. Perform D4's Linux build, MySQL 8.4 LTS, fresh schema, grants and startup checks directly on Railway with private networking before allowing public HTTPS. Hosted workflow and resource acceptance follow during D4. Physical APK acceptance remains D5. This keeps the local Windows and Expo Go workflow independent of virtualization. [D3 evidence and D4 checklist](RAILWAY_DEPLOYMENT.md#d3-local-acceptance)

## Checkpoint 5 primary location for pickup

New showcase donations use the donor's confirmed location. Post Food displays it and offers a setup link when the owner still needs to confirm it. The server checks the location ID when publishing, so a concurrent change cannot silently move a draft. Earlier donations and reservations keep their saved pickup places. Both roles use **Location** on Profile to manage their one saved pin. This updates matrix rows **8–11, 17 and 30** for the final showcase. [Publication contract](API.md#whole-donations-and-direct-reservations)

## Checkpoint 5 Stitch interface and pickup contact

Use the Stitch recent-handovers layout for Home. The screens display scoped server activity, native maps, photo uploads and recipient verification status. **Post food** on a Discover card opens the standard donation form. Any eligible recipient can reserve the resulting donation through Browse.

Owners edit contact name, phone and email on Profile above the location rows. Owners can opt in to phone sharing with their active pickup partner. Profile contacts stay separate from sign-in credentials. Active pickup details enforce the existing reservation scope and deadline before revealing the opted-in phone. This extends matrix rows **1, 17, 19, 20, 28 and 30**. [Contact API](API.md#organisation-contact-and-pickup-phone-sharing)

## Checkpoint 5 donor posting and photos

A household or other donor owner can publish after setting up a display name and confirming a location. The confirmed pin supports nearby discovery immediately. Donor screens omit verification badges and review prompts, including for historically approved accounts. Admin approval and decline apply to recipient verification. Account suspension remains available for donor moderation. Recipient approval gates Browse and reservations. Whole-donation exclusivity, private pickup snapshots and OTP handover still apply. The shared database status columns and historical decision receipts are retained.

An optional single photo can be attached when posting. The mobile picker converts the chosen image to a bounded JPEG. The backend decodes and re-encodes it before storing the bytes to remove the source metadata. The photo appears in the donor's own donation details and eligible recipient Browse details. The API omits bytes from list payloads and uses the existing no-store response policy. Revision `0012` adds one nullable column. This updates matrix rows **3–5, 8, 10–11, 15, 17, 19, 26, 30 and 33** for the showcase. Use fictional accounts and food photos in release evidence. [API contract](API.md#whole-donations-and-direct-reservations)

## Checkpoint 5 whole donations

New synthetic listings contain an ordered list of food items and a shared pickup place and deadline. One verified recipient organisation reserves the entire listing. Cancellation releases it before the deadline. OTP confirmation closes the listing and completes the reservation once. Home counts committed confirmed pickups and keeps current activity separate. Revision `0011` preserves historical rows and the existing ownership, expiry and private pickup contracts. Already-booked split pickups can finish using the original accounting. The redesigned Browse excludes these older listings. Declared-donation and request APIs retain their original contracts. This changes matrix rows 5, 7–8, 10, 15–16, 18, 20, 28 and 36 and retains the privacy and OTP rules in 17 and 19. [API contract](API.md#whole-donations-and-direct-reservations) · [Migration and walkthrough](SHOWCASE_CHECKPOINT_5.md)

## Checkpoint 5 administrator verification queue

The administrator Home screen can approve or decline recipient verification submissions, including submitted corrections from suspended recipients. The queue shows the coarse area. Decisions use the versioned, idempotent API and audit records. This covers the verification portion of matrix row 26. First-time administrator provisioning remains a local CLI operation and uses the same eight-character minimum as member registration.

## Checkpoint 5 real-pin discovery

Use place search and direct map placement when saving primary and pickup locations. A verified organisation's approved real primary pin anchors its nearby searches. Donor discovery includes opted-in recipients using their approved primary pins. Recipient Browse includes eligible donations using their pickup pins and the frozen snapshot after the first reservation. Both feeds use the same 0.02-degree coarse grid for radius filtering and displayed markers. The 10 km default and 5, 10, 25 and 50 km choices carry forward. Preserve the previous catalog, saved places and history for existing records. Demo accounts, food listings and handovers remain fictional. This supersedes the earlier Checkpoint 5 picker choice and covers matrix rows 4, 8-11, 13-14 and 17. [API contract](API.md#search-and-movable-pickup-pins)

The final picker centres on the first search result and shows alternative matches on the map. Owners can select a result, tap the map or drag the pin, then select **Confirm location** to save. Discovery places the results list below the native map and keeps it available during a map outage. Eligible donors and approved recipients can change location during an active reservation. Changes use the new point for discovery, preserve recipient approval and keep existing pickups at their original destinations. First-time recipients and recipients whose approval was revoked require an administrator's decision. This updates matrix rows 4, 10-11, 14 and 26. [Current contract](API.md#search-and-movable-pickup-pins)

The donor handles the pickup code inside the donation details. In recipient Browse, the donor's name comes first and the food items appear underneath. Tapping **Directions** from an authorised active pickup sends its frozen destination to Google Maps. The mobile app checks access and expiry before handing off. Google Maps handles the route and can open in a browser when the app is unavailable. The URL carries the destination and omits account data and pickup codes. This updates the directions and pickup UX in matrix rows 8, 14, 17-20, 30 and 32. [Walkthrough](SHOWCASE_CHECKPOINT_5.md#android-13-walkthrough)

## Checkpoint 5 initial location picker refinement (superseded)

The local portfolio workflow supports searchable fictional areas, free pin placement inside the selected demo area, and a named demo-location fallback. Real-place search uses the public Photon demo service for explicitly submitted city and area queries. A real result centres the map and supports a movable private pin. The existing fictional area remains the public discovery origin or anchor. Store only the confirmed pin and fictional pickup guidance, and preserve private pickup permissions and the frozen snapshot. All other showcase functions can run without the place-search service. This follows matrix rows 4, 10–11, 14 and 17. [API contract](API.md#search-and-movable-pickup-pins) · [Photon demo service](https://github.com/komoot/photon#demo-server)

## Checkpoint 4 map and geography implementation, 2026-12-11

The physical Android 13 spike passed all six reported checks in Expo Go `58.0.5`. Use `react-native-maps@1.29.11` with Google Maps in Expo Go for both discovery and synthetic fixture selection. Keep visible attribution, the interactive schematic, the manual picker, and the discovery list available. Defer device location permission and paid routing. Offer an external Maps URL only for explicitly allowlisted synthetic destinations following a fresh scoped pickup check. The integrated Android flow was accepted on 2026-12-12. [Spike and acceptance evidence](SHOWCASE_CHECKPOINT_4.md)

Lock the owner and organisation when submitting a primary place. Record review state and version locally with the owned primary association. The administrator checks the same version and valid submitted location under the organisation lock. Active pickups block material location changes. Existing verified organisations without a primary can choose a city manually and retain scoped pickup access. Revision `0010` leaves legacy places and pickup geography unmapped. [Database and development migration](DATABASE.md#checkpoint-4-geography)

## Checkpoint 3 acceptance, 2026-12-11

Keep the accepted direct handover, transaction and retry contracts in revision `0009`. The donor client retains a valid OTP in account-isolated process memory across navigation, backgrounding and account switching. Redisplay requires fresh authorised server status for the original issuer and the same current issuance and expiry. Uncertain connectivity hides the code until revalidation. The earlier background and account-switch clearing policy is historical. Expiry, completion, supersession, confirmed access loss and process termination clear the cached copy.

Separate actionable Donations from terminal or expired listings in History by applying a server-side view filter before paging. Fully reserved listings remain actionable while awaiting pickup and completion leaves the donation lifecycle intact. The full backend run and subsequent focused verification are recorded separately. Keep the dependencies pinned and defer the 22 SQLAlchemy `Result.tuples()` warnings, backup restoration testing and coordinated Expo SDK, Expo Go and npm evaluation. [Acceptance and limitations](SHOWCASE_CHECKPOINT_3.md)

## Approved scope amendment, 2026-12-09

The approved five-checkpoint roadmap retains direct pickup and freezes Checkpoints 1 and 2. Checkpoint 3 owns OTP handover. Geographical discovery is core scope in Checkpoint 4. Final dashboards, UI polish and verification belong to Checkpoint 5. Request-driven workflows were superseded. Inbox and push notifications, collector logistics, advanced simulations and the full administrator dashboard remain deferred. [Approved roadmap](../ROADMAP.md#active-roadmap--direct-pickup-showcase) · [Approved requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

Checkpoint 4 starts from explicit city scope, same-city mode, a 10 km nearby default and 5, 10, 25 and 50 km presets. Coarse markers and server-authoritative filters keep map and list eligibility the same. Manual location selection, privacy-safe responses and authorised immutable destinations are required. Existing unmapped locations remain unmapped until assigned. The map compatibility, schema and provider decisions were resolved in the Checkpoint 4 implementation entry. [Design and compatibility review](FOODBRIDGE_VISION_PROPOSAL.md#checkpoint-4-geography-proposal)

Checkpoint 5 adds Home as the default authenticated root. Donor tabs become Home, Donations, History and Profile. Recipient tabs become Home, Browse, Pickups and Profile. Keep the accepted navigation during Checkpoints 3 and 4. [Approved screen inventory](FOODBRIDGE_VISION_PROPOSAL.md#finished-screen-inventory)

## Historical decision - direct pickup showcase, 2026-12-07

The approved four-checkpoint direct-pickup roadmap replaces the request-driven mobile plan. The previous P2.4e was superseded before completion. Historical acceptance evidence, declared donations, request rows and their compatibility APIs are retained. Checkpoint 1 uses a distinct synthetic publication endpoint to keep existing validation and fingerprints intact. Synthetic listings store no preparation value or declaration. The backend enables synthetic posting, recipient discovery and direct reservations only by explicit local demo configuration. [Active roadmap](../ROADMAP.md#active-roadmap--direct-pickup-showcase)

Checkpoint 1 was accepted on 2026-12-08 after physical checks on Android 13 with Expo Go 58.0.5. The compact bottom bar tracks chronological navigation within each role, and organisation details refresh verification when opened. The development upgrade to `0007` preserved 205 rows across 10 application tables. Backup restoration is untested, the earlier Back failure cause is unconfirmed and dependency updates remain deferred. [Acceptance record](SHOWCASE_CHECKPOINT_1.md)

## Checkpoint 2 reservation decisions, accepted 2026-12-09

At the first successful direct reservation, freeze the five synthetic donation fields and capture the agreed pickup label and address. Later reservations reuse that snapshot. The donor's saved location can continue serving other listings. Declared listings retain their existing edit policy.

A verified recipient owner can cancel an active reservation, including when the donor has lost verification. A recipient organisation that loses verification loses write access and precise pickup details. Donor ownership permits listing cancellation under the existing lifecycle and counter guards. Expiry releases servings independently of either organisation's verification, using deadline-based reads and bounded cleanup on pickup list requests. [Direct reservation contract](API.md#checkpoint-2-direct-reservations)

Treat reservation creation and release as transactional changes to the donation balance. Stable lock ordering protects concurrent reservations and a generated active slot enforces one active reservation for each donation and recipient organisation. Audit events and applicable idempotency receipts commit with the transition. The API exposes the immutable pickup snapshot only in an authorised active detail response. The app clears it on scope change or stale access. [Database contract](DATABASE.md#checkpoint-2-direct-reservation-transactions)

Revision `0008` preserved all 244 original application rows. Checkpoint 2 is frozen after the consolidated regressions and 25 physical Android checks. Backup restoration is untested and dependency updates remain deferred. [Acceptance record](SHOWCASE_CHECKPOINT_2.md)

## Decision history

The original ADRs below retain implementation rationale and acceptance evidence. References to optional maps, earlier phase numbers and the original polish schedule describe their historical scope. The accepted 2026-12-09 amendment governs new work.

| ID | Decision | Rationale / consequence |
|---|---|---|
| ADR-01 | FoodBridge working name; Android-first mobile app | Accessible on physical phone; iOS later, name/trademark availability not verified |
| ADR-02 | React Native + Expo + TypeScript, Expo Router | Use SDK 58 with Expo Go for initial physical Android 13 testing. Use custom Android development builds when native integrations require their own runtime. |
| ADR-03 | Python FastAPI modular monolith | Simpler APIs, tests and optimization integration; no forced C++/microservices |
| ADR-04 | Native MySQL, SQLAlchemy, Alembic | Relational integrity, SQL interview depth; verify actual server version and driver support |
| ADR-05 | Windows native, no local Docker/WSL/emulator | User keeps virtualization disabled; physical Android 13, backend venv, MySQL service. Docker optional later for remote deployment only |
| ADR-06 | Self-registration, approved organizations, synthetic demo | No city/NGO/event dataset dependency; do not assume real organizations or users |
| ADR-07 | In-app OTP only | Easier than QR, no SMS cost; secure expiring single-use code per handover, separate pickup/delivery if collector added |
| ADR-08 | No event surplus prediction | Explicit user exclusion; event organizers can still post actual surplus |
| ADR-09 | Eligibility before score, greedy MVP, graph simulation V3 | Deliver functional transaction first; advanced optimizer benchmarked, not promised optimal logistics |
| ADR-10 | Reserve on offer and validate the existing reservation on acceptance | Acceptance checks current eligibility under lock and keeps the counters unchanged even when zero servings remain unreserved. Expiry and cancellation release eligible reservations once. |
| ADR-11 | Direct pickup in MVP, collector later | Reduces roles and dependencies for first working release; post-pickup exceptions need human review |
| ADR-12 | Optional maps, routing and Phase 6 Expo Push | The list, straight-line score and MVP inbox work with optional integrations disabled. Enable integrations only with explicit configuration. |
| ADR-13 | Separate simulation/test persistence | Reproducible, no real notifications or production mutations |
| ADR-14 | Short-lived JWT + rotated refresh, Argon2id | Server authorization and revocable refresh; avoid external identity vendor |
| ADR-15 | Exact coordinates private | Only authorized assigned participants; no public personal addresses or continuous tracking |
| ADR-16 | One active request per org/location; integer servings | Simplifies capacity accounting and graph assumptions; shared capacity across locations is future work |
| ADR-17 | Local development before optional cloud | No paid services required; no production readiness or real food safety certification claims |
| ADR-18 | FastAPI/MySQL notification inbox before Gate 4 | P4.6 adds offer, acceptance, cancellation, expiry and completion events with read/unread controls. Inbox events commit with allocation changes. Expo Push is optional in Phase 6. |
| ADR-19 | Create `locations` in P1.1 | Phase 2 donations and requests reference the existing table. |
| ADR-20 | Validate configuration when each capability is introduced | P0.6 liveness is independent of credentials. P0.7 readiness checks MySQL and other required dependencies using dedicated credentials. Phase 1 auth requires a JWT secret and Phase 4 handover verification requires a separate OTP HMAC secret. |
| ADR-21 | Compare normalized emails exactly | Share a P1.2 normalizer that trims and lowercases addresses and preserves dots and plus suffixes. Use `utf8mb4_0900_bin` for the unique email column and the controlled role and status columns. Preserve the schema default collation. |
| ADR-22 | Allow one successor per refresh session | A unique nullable self-reference permits multiple independent initial sessions and one successor per predecessor. P1.2 owns same-user and atomic rotation checks. |
| ADR-23 | Add idempotency persistence in P1.3 | Organisation verification is its first caller. P1.1 revision `0002` creates the six identity tables. |
| ADR-24 | Fix each refresh family's expiry at login | Rotation preserves the original deadline. Reuse or logout revokes the affected family's active refresh session. Independent logins retain their own families. |
| ADR-25 | Pin access tokens to HS256, issuer and audience | Generate an environment-specific 32-byte signing key. Fetch the current account for protected requests and use short expiry for already-issued access tokens. |
| ADR-26 | Bound local authentication abuse | Use a per-process rate limiter and cap concurrent Argon2id work. This supports the single-worker prototype. Shared throttling is deferred. |
| ADR-27 | Separate organisation membership from global roles | Matching members can read. Owners can manage the name and onboarding locations. Active admins can review and verify profiles. Admin status alone gives no exact location access. |
| ADR-28 | Check the expected status for an explicit verification action | Active admins approve, reject, or suspend under an organisation row lock. A bounded reason code and latest decision actor/time preserve a sanitized audit trail. |
| ADR-29 | Replay verification results from their audit events | Revision `0003` stores hashed keys and request fingerprints scoped to actor and operation. Replays return the original decision for 24 hours. Unreused expired keys need future cleanup. |
| ADR-30 | Provision synthetic admins through the local CLI | Use the dedicated loopback development app account and a private password prompt. Normalize and hash credentials with the existing auth code. Refuse to alter conflicting accounts. |
| ADR-31 | Keep mobile access tokens in memory and persist scoped refresh tokens in SecureStore | Single-flight rotation clears the old stored token before transmission and persists the replacement before releasing waiting requests. An ambiguous refresh requires sign-in. |
| ADR-32 | Resolve organisation membership from the authenticated API | The read-only self lookup supports onboarding after reinstall or sign-in on a different phone. It exposes the matching profile and membership role. |
| ADR-33 | Schedule the visual redesign for Phase 8 | P1.4's interface is accepted for development. Preserve the emerald theme and shared components, and fix functional layout, scrolling and accessibility issues as they arise. Phase 8 owns branding, dashboard design and visual polish. |
| ADR-34 | Keep verified Expo SDK 58 pins for mobile authentication | Retain Expo `58.0.26`, Expo Router `58.0.32` and SecureStore `58.0.3`. Review the recommended Expo `~58.1.0` and Expo Router `~58.0.33` as deferred maintenance with mobile and Android regression checks. |
| ADR-35 | Version each organisation verification decision | Revision `0004` initializes each organisation to version 0. New decisions check both version and status under the row lock, so a decision from an earlier occurrence of a status is rejected. Record the committed version on the audit event for exact idempotent replay. Use 0 for the result version of unexpired pre-migration replays. |
| ADR-36 | Back ADR-16 with a generated unique slot and reuse Phase 1 locations | Revision `0005` indexes `(recipient_org_id, location_id, open_slot)`. Terminal rows have a null slot and can repeat. Future services retain organisation and location locks. Simple FKs preserve parent existence and the existing locations schema, and the service checks ownership under lock. An elapsed request still occupies the slot until its lifecycle changes. |
| ADR-37 | Store explicit synthetic handling and compatibility declarations | Typed inputs and MySQL checks validate bounded codes, counters, windows and compatibility arrays. Missing or unknown compatibility fails future eligibility. Attestation is donor-reported. FoodBridge provides no certification or guarantee of allergen absence. |
| ADR-38 | Replay immutable donation receipts through the existing audit reference | Create and cancel share one server timestamp with the persisted mutation and audit event. Replay rechecks current scope and reconstructs the original receipt. Detail supplies the current representation. |
| ADR-39 | Refresh donor attestation when food or declaration values change | Verified donor owners edit under the donation lock. Food or declaration changes require fresh attestation and share the update time. Quantity and location edits preserve attestation unless a food or declaration value also changes. Same-field concurrent edits follow last-successful-write behavior. |
| ADR-40 | Validate recipient distance directly from the original JSON token | Bounded raw create and PATCH bodies preserve decimals before validation. Valid values normalize to scale three for storage and fingerprints. The typed projection emits a JSON number. The decimal storage bound is independent of matching policy. |
| ADR-41 | Use the existing request OPEN slot and audit-backed receipts | The verified recipient owner writes under actor, membership, organisation, location and request locks. Cancellation releases the slot without changing counters. Elapsed OPEN rows remain for P2.5. PATCH uses locked merge and preserves no-op history. Phase 3 owns reservation-history guards and release behavior. |
| ADR-42 | Discover owned locations through a membership-scoped collection | The backend returns only paginated IDs and labels for the caller's own organisation in any verification state. Exact location fields remain behind existing scoped detail. Repeatable-read paging uses the existing schema and index. |
| ADR-43 | Separate donor and recipient routes and scope recovery to the signed-in organisation | Role guards protect route groups. Current membership and resource checks precede writes. The shared picker displays only scoped IDs and labels. Pending mutations remain in memory, and a current read precedes completion or reconciliation. The donor form requires a new review if the declaration changed during a substantive edit. |

The P2.1 acceptance run on 2026-12-05 verified ADR-36 and ADR-37 against MySQL 26.10.0. The approved `ix_food_requests_recipient_org_id` gives the recipient foreign key an ordinary index alongside the generated-slot unique key. [Accepted migration results](P2_1_DEVELOPMENT_MIGRATION.md#accepted-result-2026-12-05)

The P2.2 acceptance run on 2026-12-05 verified ADR-38 and ADR-39 through local MySQL regression and live API checks. [Accepted donation API results](P2_2_DONATION_ACCEPTANCE.md#accepted-result-2026-12-05)

The P2.3 acceptance on 2026-12-06 verified ADR-40 and ADR-41 through the user-run local regression and live API checks. [Accepted recipient request results](P2_3_REQUEST_ACCEPTANCE.md#accepted-result-2026-12-06)

The P2.4a acceptance on 2026-12-06 verified ADR-42 through the user-run MySQL regression and loopback smoke test. [Accepted location discovery results](P2_4A_LOCATION_ACCEPTANCE.md#accepted-result-2026-12-06)

### Deferred verification review

- Plan cleanup for expired idempotency rows that have never been reused, while preserving the replay window.

### P1.5 security maintenance

- **Phase 1 acceptance.** On 2026-12-03, Amit confirmed the complete Gate 1 scenario using Windows PowerShell 5.1 and a physical Android 13 phone. The [acceptance record](GATE_1_ACCEPTANCE.md#accepted-result-2026-12-03) includes the authorization, verification, replay and mobile session results.
- **Windows tooling security.** The targeted lockfile update moved the single shared `cross-spawn` instance from 7.0.6 to 7.1.2 within all consumers’ declared ranges. Both npm audits stopped reporting the critical entry. Windows Metro startup, Android fingerprint generation, and both Android exports passed with the existing Expo pins. [GHSA-ghv9-86vm-4v8m](https://github.com/advisories/GHSA-ghv9-86vm-4v8m)
- **Remaining build tooling advisories.** Both audits report three moderate package entries from `expo` → `@expo/fingerprint` → `minimatch`. Android development and release source maps contained none of these fingerprint or glob-matching modules. The inspected Fingerprint code uses the default glob optimization level and does not call `minimatch.escape()`. Accepted for the local MVP with fingerprint ignore patterns and inputs under trusted project control. Before public deployment, adopt compatible upstream fixes for both advisories, repeat the security assessment of the runtime and build environment, and rerun fingerprint, Windows Metro and Android export checks. Keep the current Expo pins for P1.5. The currently published Fingerprint releases checked still require `minimatch ^10.2.6`, while both fixes are available in 11.0.8. [Glob amplification advisory](https://github.com/advisories/GHSA-g3hv-75wg-m249) · [Glob escaping advisory](https://github.com/advisories/GHSA-c859-jr93-m5j4)
- **Prototype limitations.** Throttling is process-local, existing access tokens can survive refresh revocation until expiry, and expiry retains unused idempotency rows until cleanup is implemented. Retain the hosted-deployment work listed in [architecture](ARCHITECTURE.md).

## Initial configuration assumptions (adjustable, not validated)
- 30/30/25/15 score weights; configurable, versioned.
- Offer TTL 10 minutes, subject to actual deadline; OTP 5 minutes, 5 wrong attempts per rolling 15-minute window and 3 issues per window; generation must not reset failed attempts. Exact thresholds may be revised with tests. Token access TTL 15 minutes; refresh TTL 7 days. Rate limits are prototype starting values, not security guarantees.
- Greedy scoring uses Haversine; route API affects later route suggestions, not scoring unless a new algorithm version is documented.
- Use `develop` for ongoing development and keep `main` stable. Follow the phase gate, review and approval requirements in [AGENTS.md](../AGENTS.md#branching-and-release-policy). Preserve the existing README.

## Initial setup notes (historical)
User reported successful Git/Node/npm/npx/Python/pip/Java/Javac/ADB commands, corrected JAVA_HOME, installed SDK 36/37, running MySQL2610 on port 3306, clean cloned Git repository. Physical device connectivity, actual server version/authentication, database migration, compatible Expo SDK and Python package versions, and Android build remain untested. Verify during Phase 0. No code or repository changes are implied by these documents.

## Decision amendment template
- Date / ID / status: proposed, accepted, superseded
- Context and problem
- Options considered
- Decision and rationale
- Consequences / migration / tests
- Docs and roadmap tasks affected

# FoodBridge — technical architecture

## Active architecture — direct pickup

FoodBridge is a local portfolio showcase for households and other donors and nearby verified recipient organisations. Donor owners publish multi-item donations, optionally attach a food photo, and issue pickup OTPs. One verified recipient organisation reserves each entire donation and confirms pickup. Checkpoint 5 counts committed pickups on organisation-scoped Home dashboards. Checkpoints 1-4 retain their accepted historical records and historical request and declared-donation data is preserved. The app router exposes the active pickup workflow. [Active roadmap](../ROADMAP.md#active-roadmap--direct-pickup-showcase)

Synthetic publication uses the loopback-only route introduced in Checkpoint 1. It accepts food items and a deadline and binds each new donation to the donor's saved location. Discovery exposes the items, donor name, coarse geography and deadline through a verified-recipient projection. The booking transaction checks the same discovery scope before assigning the pickup. A location referenced by a published donation is immutable and a new saved location affects subsequent publications. Precise locations stay scoped to active authorised pickups. [Checkpoint 1 acceptance](SHOWCASE_CHECKPOINT_1.md)

## System boundaries
```mermaid
flowchart TD
  M[Expo mobile app] <-->|REST JSON| A[FastAPI modular monolith]
  A --> S[Auth, organisations, donations and reservations]
  S --> R[SQLAlchemy repositories and transactions]
  R --> D[(Native MySQL)]
```
Mobile calls FastAPI, which uses the local classic MySQL listener at `127.0.0.1:3306`. The verified Windows setup disables X Protocol. Run integration tests against the guarded disposable schema. The accepted `v0.4.0` showcase uses a single API and a native MySQL service. The pending hosted design uses one FastAPI service and private MySQL on Railway Free, with separate migration, reviewer access and cold-start acceptance. [Verified MySQL configuration](../README.md#verified-loopback-only-configuration) · [Hosted Android plan](ANDROID_APK_HOSTED_PLAN.md)

## Showcase source tree

The Railway showcase selects hosted mode explicitly and validates the generated HTTPS hostname. It serves the active workflow with donor/recipient self-registration, preserves recipient approval, and keeps archived write routes offline. MySQL uses a private persistent service with separate runtime and forward-only operator migration configuration. One worker enforces shared authentication quotas, and authenticated traffic schedules bounded cleanup. The API closes database connections on return to support idle sleep. D4 builds and verifies the API privately on Railway before assigning a public domain. [Railway deployment contract and limits](RAILWAY_DEPLOYMENT.md)

```text
FoodBridge/
  AGENTS.md
  ROADMAP.md
  README.md
  .gitignore
  .env.example
  docs/
  mobile/
    app/                    # Expo Router role groups
    components/             # reusable accessible UI
    services/               # API clients, secure session, workflow policies
    constants/
    tests/
    package.json
    package-lock.json
  backend/
    app/
      main.py
      api/v1/               # routes, dependencies
      core/                 # settings, errors, security, logging
      models/               # SQLAlchemy entities
      schemas/              # Pydantic input/output
      services/             # business rules, transaction orchestration
    alembic/
    tests/
    requirements.txt        # pinned runtime dependencies
    requirements-dev.txt    # pinned tests and lint tools, plus runtime dependencies
    pyproject.toml          # pytest and Ruff settings
    alembic.ini
  scripts/                  # guarded local migration procedures
```
The root Expo Router stack gates `(app)` on the signed-in session. Within `(app)`, `(showcase)` shows role-specific tabs and the stack handles focused screens. The backend authorizes each endpoint independently.

## Local setup on Windows
P0.4 verified PowerShell 7.6.9, Git 2.55, Node 24.22.3, npm/npx 11.19.1, Python 3.14.6, Microsoft OpenJDK 17.0.21.1, Android SDK APIs 36 and 37, and ADB 37.0.3. The native MySQL service is `MySQL2610` on port 3306. Backend dependency compatibility and MySQL version and authentication checks belong to P0.6 and P0.7. Check the Android minimum supported version when selecting an Expo SDK for the physical phone.

Start the P0.6 liveness API from the repo root. `/api/v1/health` checks the API process and needs no DB credentials, JWT secret or OTP secret. The runtime and development dependencies were verified on Windows with CPython 3.14.6.
```powershell
cd backend
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```
For P0.7, follow the [Windows MySQL setup](../README.md#configure-local-mysql-for-p07) for the dedicated runtime, migration and test accounts. Pydantic Settings resolve the root `.env` from the backend source path and prefer process environment overrides. SQLAlchemy uses `URL.create`, pre-ping and bounded pool and connection timeouts. The app builds the engine at startup when configuration is valid, opens database connections on demand and disposes the pool on shutdown. Sessions from `Database.sessions` are scoped with a context manager. Callers own transaction boundaries.

Alembic shares the application's MySQL settings and declarative metadata. The baseline revision records migration history without creating business tables. Use `alembic -x target=test upgrade head` for an explicitly isolated smoke test. The test target validates its configured and authenticated database and account before any writes.

`/api/v1/ready` checks MySQL connectivity and valid authentication configuration. It returns 200 when ready and 503 if either is unavailable. Liveness is independent of both. Authentication requires `JWT_SECRET`. OTP handover uses a separate, stable server-side `OTP_SECRET`.

Authentication routes use typed schemas and a service over the existing SQLAlchemy sessions. The bearer dependency verifies the JWT and loads the user's current account. JWTs carry only an internal user ID, issuer, audience, and timestamps. Argon2id uses 19 MiB, two passes and one lane per operation. Each process permits four concurrent password operations and uses a dummy hash for unknown accounts. Fixed one-minute windows cap registration at 8 per source IP, login at 30 per IP and 10 per normalized email, and refresh and logout at 120 each per IP. Limiter state is bounded, process-local and resets on restart. Keep one worker for the local prototype.

Use loopback or USB forwarding for synthetic local auth tests and HTTPS for hosted credentials and tokens. Disable raw URL access logging locally. Local background maintenance prunes expired refresh sessions and idempotency records. The hosted plan addresses proxy trust, single-worker throttling and cleanup compatible with Railway sleep. Account recovery, email ownership verification and signing-key rotation with overlap remain deferred. Existing access tokens expire naturally after logout or replay. Account checks still apply on each protected request. Recheck runtime and build-tooling dependencies before hosted acceptance. [Hosted Android plan](ANDROID_APK_HOSTED_PLAN.md) · [Historical P1.5 maintenance decision](DECISIONS.md#p15-security-maintenance)

Organisation routes reuse the bearer dependency. The service reloads the actor inside each transaction and locks the actor before writes. A global role controls what sort of organisation a user can onboard and whether the user can verify profiles. A membership controls access to a particular organisation. Location writes lock the organisation before the location row to serialize against suspension. Exact location fields are returned only to matching organisation members in P1.3. Verification compares the expected status and version under the organisation lock. A new decision increments the version and stores the versioned audit event and hashed idempotency key in the same transaction. See the [organisation API](API.md#organisation-onboarding-and-verification) for the request contracts and [database contract](DATABASE.md#p13-onboarding-and-verification-transactions) for retention and lock order.

From the repository root, start the mobile app in PowerShell:
```powershell
cd mobile
npm ci
npm exec -- expo start --go --localhost --port 8081 --clear
```
Use USB forwarding and Expo Go for SDK 58 on the physical Android 13 phone. The walkthrough also documents the explicit local demo flag for the backend. [Showcase launch instructions](SHOWCASE_CHECKPOINT_1.md#physical-android-13-walkthrough)

Expo Go uses the existing `react-native-maps` renderer. The Android release flag selects MapLibre at bundle time and excludes the Google Maps package from the generated native release. Both renderers use the same server discovery, place search, and pickup contracts. [Windows build from source](ANDROID_APK_HOSTED_PLAN.md#windows-build-from-source)

The mobile Fetch client reads `EXPO_PUBLIC_API_BASE_URL` through Expo and validates JSON responses from `/health` and `/ready`, with a five-second deadline per request. The connection panel appears only in development mode, including Expo Go. Android 10 (API 29) is the minimum supported target and Android 13 is the primary physical test device.

In P1.4, authentication uses the same typed client with Expo's native Fetch transport on Android and redirects disabled. Sign-in and protected requests use HTTPS except for development loopback. Registration creates the account and returns to sign-in. The root Expo Router stack gates its auth and application groups on session restoration and removes protected history on sign-out. The authenticated home reads the caller's membership and current verification status from `GET /users/me/organisation`. Owners can create a matching organisation or change its name. The app does not retrieve location fields.

P2.4a adds backend location discovery at `GET /locations`. Active donor and recipient owners and members can rediscover their own organisation's IDs and selection labels across sessions. The existing private detail route retains its membership check. The mobile donation selector uses the scoped list and synthetic creation supplies fixed fixture values. Checkpoint 2 reads the agreed pickup details through the scoped reservation detail route. [Owned location contract](API.md#owned-location-discovery)

The authenticated stack separates donor, recipient and shared location routes. Screens confirm membership on focus and foregrounding, then load scoped pages or current detail. A backgrounded screen discards pending read results. New writes require current access, and eligible edits send only intended changes. Pending operations remain in signed-in memory through navigation. An ambiguous PATCH or location creation requires a scoped read and explicit review. A validated keyed receipt triggers a current detail read. [Mobile acceptance runbook](P2_4_MOBILE_ACCEPTANCE.md)

The session controller keeps access tokens in memory and stores only the refresh token plus its API URL scope in Expo SecureStore. On launch it rotates a stored token and validates `/users/me` before opening authenticated routes. During an active session, the shared refresh validates that the replacement access token resolves to the same account and updates the account profile. Concurrent 401s wait for profile validation and the SecureStore write before using the replacement token. A 401 with that replacement ends the session when the token is still current and no newer rotation is in progress. The old refresh token is removed from storage before transmission, which prevents replay after an ambiguous timeout or interruption. If profile validation or the storage write fails after rotation, the app signs out locally and attempts to revoke the returned token family. Logout drops local access immediately and attempts server revocation. A session generation and a serialized storage queue prevent late operations from restoring a previous login. When secure storage is inaccessible, the app reports the failure. If removal and overwrite both fail, clearing app data may be necessary before reopening.

For P0.8, prefer USB `adb reverse` with Uvicorn and Metro bound to loopback. On trusted private Wi-Fi, bind Uvicorn to the laptop's specific Wi-Fi IPv4 address and use existing scoped access. Keep MySQL port 3306 local. The phone needs only the API URL. Read the [Windows launch and device checks](../README.md#test-the-phone-to-backend-connection). Use HTTPS for deployed builds.

## Domain flow and transactions

1. **Checkpoint 1, implemented.** A verified donor owner posts a synthetic listing under explicit demo configuration with an owned pickup location and a future deadline. Browse returns open synthetic listings with a future pickup deadline and positive available servings. The donor can edit and cancel eligible listings with existing scoped protections and mutation recovery.
2. **Checkpoint 2, accepted 2026-12-09.** A verified recipient owner reserves part of a synthetic donation directly. Mutations check live access and availability under ordered locks. The reservation transition, serving delta, audit event and applicable idempotency receipt commit together. The first reservation permanently freezes the five donation fields and captures the existing fictional pickup label and address for later reservations on that listing. Cancellation or expiry releases the reserved servings once. Recipient pickup detail checks ownership, both organisations' current verification, active status and the deadline before disclosing the snapshot. [Reservation semantics](DATABASE.md#checkpoint-2-direct-reservation-transactions)
3. **Checkpoint 3, accepted 2026-12-11.** A verified donor owner issues a short-lived OTP and a verified recipient owner confirms a reservation. OTP consumption, the move from reserved to completed servings, the audit event and the applicable receipt commit in one transaction. The donor list filters actionable and historical donations server-side before paging. Fully reserved donations stay active while awaiting pickup. The mobile app retains donor OTPs only in account-isolated process memory and requires fresh matching server status before redisplay. [Checkpoint 3 acceptance](SHOWCASE_CHECKPOINT_3.md)
4. **Checkpoint 4, accepted.** The backend filters by city and distance and supplies one result set for maps and lists. The app uses coarse markers with native pins, a schematic and manual selection. Authorised pickups use an immutable destination, and legacy locations stay unmapped until explicitly assigned. Nearby discovery defaults to 10 km with 5, 10, 25 and 50 km presets. Same-city discovery uses the selected city. [Acceptance record](SHOWCASE_CHECKPOINT_4.md)
5. **Checkpoint 5.** Home is the authenticated root. The donor tabs are Home, Donations, History and Profile. The recipient tabs are Home, Browse, Pickups and Profile. Manage organisation handles setup for both roles and verification for recipients. Profile opens the Location screen to view and edit the saved map pin. The Home read uses the current organisation scope and committed reservation rows on MySQL, with server deadlines for active counts. [Finished screen inventory](FOODBRIDGE_VISION_PROPOSAL.md#finished-screen-inventory) · [Home API](API.md#checkpoint-5-home-summary)

Checkpoint 5 uses approved real primary pins as origins for both nearby feeds. An eligible donor sees opted-in recipients' coarse primary markers, and a verified recipient sees eligible listings' coarse pickup markers. The map and list appear together and use the same server-side radius filters. The list remains available during a map outage. Place search uses Photon, and owners can also place a pin directly on the map. Eligible donor owners and approved recipient owners can change their saved pin without a new review. Published donations keep their original pickup location, including after the first reservation. [Real-pin discovery contract](API.md#search-and-movable-pickup-pins)

### Handover and Home totals

```mermaid
sequenceDiagram
  participant D as Donor
  participant R as Recipient
  participant A as FastAPI
  participant M as MySQL
    R->>A: Reserve entire donation
    A->>M: Commit exclusive reservation and freeze destination
  D->>A: Issue a pickup code
  A-->>D: Return current issuance and code
  R->>A: Verify the code for the pickup
    A->>M: Close donation, complete pickup and commit receipt
  M-->>A: Commit succeeds
  A-->>R: Return completion receipt
  Note over D,R: Each organisation refreshes Home independently
  D->>A: Read donor Home
  R->>A: Read recipient Home
  A->>M: Aggregate scoped committed reservation rows
```

The donor and recipient queries use the same completion records. Each Home request uses one repeatable-read snapshot for membership, completion totals and activity. Completion receipts preserve their existing retry semantics. Home reloads on tab focus, foreground return and explicit refresh. A transient failure can display the last safe counts for the same signed-in scope. Changing accounts or losing read access clears those counts.

## Failure handling
- Validation: 422 for malformed data; 409 for business conflicts; 401/403/404 as defined in API.md. Never expose stack traces.
- Deadlocks/conflicts: retry bounded transactions or return retryable conflict; use consistent lock order. Idempotency handles ambiguous mobile retries.
- Offline: read-only cache, no pending offline writes for reservation/OTP. Clearly show stale data.
- Expiry uses the donation deadline in server UTC. Pickup reads apply the deadline immediately. A successful pickup list read then processes one bounded batch, including suspended organisations.
- Privacy relies on a dedicated, non-cacheable pickup detail response. The mobile screen clears precise details on blur, loss of access or session change and hides them at the deadline and while a mutation is unresolved.
- OTP visibility is scoped to the issuing account, organisation, reservation and issuance. Backgrounding, switching accounts and uncertain connectivity hide a retained code. The same code can return after fresh authorisation and issuance validation, within the original expiry and without another issuance. Expiry, completion, supersession, confirmed access loss and process termination clear the cached copy.

## Test and release design
Test authorisation and validation at the API, and use disposable MySQL for migrations, transaction and idempotency coverage. Checkpoint 3 accepted OTP completion races, donor list filtering and final retention on Android 13. Use focused mobile tests during development, followed by consolidated regression and physical Android acceptance for the showcase release. Checkpoint plans and final release acceptance reference the approved requirements matrix. [Checkpoint 2 evidence](SHOWCASE_CHECKPOINT_2.md) · [Checkpoint 3 evidence](SHOWCASE_CHECKPOINT_3.md) · [Requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

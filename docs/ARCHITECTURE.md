# FoodBridge — technical architecture

## System boundaries
```mermaid
flowchart TD
  M[Expo mobile app] <-->|REST JSON| A[FastAPI modular monolith]
  A --> S[Domain services: auth, donations, requests, allocations, OTP, inbox]
  S --> R[SQLAlchemy repositories and transactions]
  R --> D[(Native MySQL)]
  S --> E[Pure eligibility and allocation engine]
  A --> I[Optional routing and push adapters]
  M --> T[Optional licensed map tiles]
  A --> X[Admin-only isolated simulation]
  X --> E
```
Mobile never connects to MySQL. FastAPI uses the local classic MySQL listener at `127.0.0.1:3306`. The verified Windows setup disables X Protocol, so port `33060` has no listener. See the [verified MySQL configuration](../README.md#verified-loopback-only-configuration). Keep routing API keys on the backend. Use one API and DB for core prototype, separate simulation/test environments. No Docker, WSL, hypervisor or local emulator required. No microservices, job broker or C++ extension for MVP.

## Target tree (scaffold incrementally)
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
    services/               # API client, secure session, adapters
    hooks/
    store/
    types/
    constants/
    assets/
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
      repositories/         # query and persistence operations
      services/             # business rules, transaction orchestration
      algorithms/           # pure matching and optimization
      integrations/         # routing, push adapters
      simulation/           # seeded generator and benchmarks
    alembic/
    tests/
    requirements.txt        # pinned runtime dependencies
    requirements-dev.txt    # pinned tests and lint tools, plus runtime dependencies
    pyproject.toml          # pytest and Ruff settings
    alembic.ini
  scripts/                  # local setup, seed, benchmark
  .github/workflows/        # CI when implemented
```
Use feature modules within these layers when useful. Expo Router groups `(auth)`, `(donor)`, `(recipient)`, `(collector)`, `(admin)` are navigation conventions, not authorization boundaries. Backend protects each endpoint.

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

`/api/v1/ready` checks MySQL connectivity and valid authentication configuration. It returns 200 when ready and 503 if either is unavailable. Liveness is independent of both. Authentication requires `JWT_SECRET`; the OTP HMAC secret becomes required with Phase 4 handover verification. Optional integrations stay disabled unless explicitly enabled and configured.

Authentication routes use typed schemas and a service over the existing SQLAlchemy sessions. The bearer dependency verifies the JWT and loads the user's current account. JWTs carry only an internal user ID, issuer, audience, and timestamps. Argon2id uses 19 MiB, two passes and one lane per operation. Each process permits four concurrent password operations and uses a dummy hash for unknown accounts. Fixed one-minute windows cap registration at 8 per source IP, login at 30 per IP and 10 per normalized email, and refresh and logout at 120 each per IP. Limiter state is bounded, process-local and resets on restart. Keep one worker for the local prototype.

Use loopback or USB forwarding for synthetic local auth tests and HTTPS for deployed credentials and tokens. Disable raw URL access logging locally. Shared throttling for multiple workers, trusted reverse-proxy configuration, account recovery, email ownership verification, signing-key rotation with overlap, and refresh record cleanup remain deferred. Existing access tokens expire naturally after logout or replay. Account checks still apply on each protected request. Before public deployment, apply compatible upstream fixes for the remaining build-tooling advisories and repeat the security assessment for the intended runtime and build environment. See the [P1.5 maintenance decision](DECISIONS.md#p15-security-maintenance).

Organisation routes reuse the bearer dependency. The service reloads the actor inside each transaction and locks the actor before writes. A global role controls what sort of organisation a user can onboard and whether the user can verify profiles. A membership controls access to a particular organisation. Location writes lock the organisation before the location row to serialize against suspension. Exact location fields are returned only to matching organisation members in P1.3. Verification compares the expected status and version under the organisation lock. A new decision increments the version and stores the versioned audit event and hashed idempotency key in the same transaction. See the [organisation API](API.md#organisation-onboarding-and-verification) for the request contracts and [database contract](DATABASE.md#p13-onboarding-and-verification-transactions) for retention and lock order.

From the repository root, start the mobile app in PowerShell:
```powershell
cd mobile
npm ci
npm start
```
Initial mobile testing uses Expo Go for SDK 58 on the physical Android 13 phone over trusted Wi-Fi. Follow the [README launch instructions](../README.md). Custom Android development builds on the same phone are the future path for native integrations that require their own native runtime. Use a compatible JDK and Android SDK for those builds.

The mobile Fetch client reads `EXPO_PUBLIC_API_BASE_URL` through Expo and validates JSON responses from `/health` and `/ready`, with a five-second deadline per request. The connection panel appears only in development mode, including Expo Go. Android 10 (API 29) is the minimum supported target and Android 13 is the primary physical test device.

In P1.4, authentication uses the same typed client with Expo's native Fetch transport on Android and redirects disabled. Sign-in and protected requests use HTTPS except for development loopback. Registration creates the account and returns to sign-in. The root Expo Router stack gates its auth and application groups on session restoration and removes protected history on sign-out. The authenticated home reads the caller's membership and current verification status from `GET /users/me/organisation`. Owners can create a matching organisation or change its name. The app does not retrieve location fields.

P2.4a adds backend location discovery at `GET /locations`. Active donor and recipient owners and members can rediscover their own organisation's IDs and selection labels across sessions. The existing private detail route retains its membership check. The mobile workflows use the scoped list for owned-location selection and rediscovery. Synthetic creation supplies fixed fixture values. The screens fetch no private location detail. Allocation-based disclosure of exact pickup details belongs to a later phase. [Owned location contract](API.md#owned-location-discovery)

The authenticated stack separates donor, recipient and shared location routes. Screens confirm membership on focus and foregrounding, then load scoped pages or current detail. A backgrounded screen discards pending read results. New writes require current access, and eligible edits send only intended changes. Pending operations remain in signed-in memory through navigation. An ambiguous PATCH or location creation requires a scoped read and explicit review. A validated keyed receipt triggers a current detail read. [Mobile acceptance runbook](P2_4_MOBILE_ACCEPTANCE.md)

The session controller keeps access tokens in memory and stores only the refresh token plus its API URL scope in Expo SecureStore. On launch it rotates a stored token and validates `/users/me` before opening authenticated routes. During an active session, the shared refresh validates that the replacement access token resolves to the same account and updates the account profile. Concurrent 401s wait for profile validation and the SecureStore write before using the replacement token. A 401 with that replacement ends the session when the token is still current and no newer rotation is in progress. The old refresh token is removed from storage before transmission, which prevents replay after an ambiguous timeout or interruption. If profile validation or the storage write fails after rotation, the app signs out locally and attempts to revoke the returned token family. Logout drops local access immediately and attempts server revocation. A session generation and a serialized storage queue prevent late operations from restoring a previous login. When secure storage is inaccessible, the app reports the failure. If removal and overwrite both fail, clearing app data may be necessary before reopening.

For P0.8, prefer USB `adb reverse` with Uvicorn and Metro bound to loopback. On trusted private Wi-Fi, bind Uvicorn to the laptop's specific Wi-Fi IPv4 address and use existing scoped access. Keep MySQL port 3306 local. The phone needs only the API URL. Read the [Windows launch and device checks](../README.md#test-the-phone-to-backend-connection). Use HTTPS for deployed builds.

## Domain flow and transactions
1. Verified donor creates listing and verified recipient creates active request. Server checks input and deadlines.
2. Matching service loads candidates and calls pure eligibility/scoring engine. Proposed offers are advisory until transaction locks rows and rechecks all conditions.
3. Persist `OFFERED` allocations and reserve both quantities in the same transaction. Expire offers promptly. Under the same lock order, acceptance checks the existing supply and demand reservation and current eligibility, then changes the allocation state without changing quantity counters. Zero unreserved servings are valid for an already reserved offer.
4. Direct flow: `OFFERED -> ACCEPTED -> COMPLETED` with donor-issued OTP entered by recipient. Collector flow (later): `ACCEPTED -> PICKUP_ASSIGNED -> IN_TRANSIT -> COMPLETED` with two separate confirmations. Rejection/cancellation/expiry only before pickup release balances; after pickup set `EXCEPTION` for manual review and retain reservation.
5. Completion atomically moves quantities from reserved to completed and appends status and audit records. In P4.6, the FastAPI/MySQL inbox persists deduplicated offer, acceptance, cancellation, expiry and completion notifications in the same transaction as the corresponding allocation change. FastAPI serves each user's inbox and read/unread updates. In Phase 6, optional Expo Push dispatch runs only after commit.
6. Overall donation and request status derived from quantities and open/closed/deadline state, not a single allocation status. Partial completion is normal.

## Failure handling
- Validation: 422 for malformed data; 409 for business conflicts; 401/403/404 as defined in API.md. Never expose stack traces.
- Deadlocks/conflicts: retry bounded transactions or return retryable conflict; use consistent lock order. Idempotency handles ambiguous mobile retries.
- Offline: read-only cache, no pending offline writes for reservation/OTP. Clearly show stale data.
- Routes/maps/push: timeout, cache, fall back to list and approximate distance. No invented road ETA. The core flow remains available.
- Expiry: request-time validation plus periodic sweep with safe idempotency. Local dev can run one worker/process; avoid duplicate jobs if scaled. Use UTC and injected clock for tests.
- Privacy: structured logs with IDs, no OTP, tokens, passwords or precise coordinates. Offer details reveal pickup information only after acceptance or assignment to authorized participants. Inbox and push payloads exclude OTPs and precise pickup details.

## Test and release design
Unit: eligibility/score/allocation/state machine/OTP. Integration: real separate MySQL DB migrations, transactions, concurrent accept/offer and idempotency. API: auth/role/ownership/validation. Mobile: typecheck, form and navigation tests plus manual physical phone smoke. External APIs mocked in CI. Benchmarks isolated, seed and runtime environment recorded. GitHub Actions and optional deployment containers later; no local virtualization prerequisite. APK and README after complete demo. Never claim real deployment readiness without independent safety/privacy/operational review.

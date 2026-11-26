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
Mobile never connects to MySQL. Keep routing API keys on the backend. Use one API and DB for core prototype, separate simulation/test environments. No Docker, WSL, hypervisor or local emulator required. No microservices, job broker or C++ extension for MVP.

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
    requirements.txt        # pinned compatible versions
    alembic.ini
  scripts/                  # local setup, seed, benchmark
  .github/workflows/        # CI when implemented
```
Use feature modules within these layers when useful. Expo Router groups `(auth)`, `(donor)`, `(recipient)`, `(collector)`, `(admin)` are navigation conventions, not authorization boundaries. Backend protects each endpoint.

## Local setup on Windows
Reported installed: Git 2.55, Node 24.22.3, npm/npx 11.19.1, Python 3.14.6 via `py`, JDK 17, Android SDK API 36 and 37/build tools 36.0.0, ADB, VS Code, MySQL service MySQL2610 port 3306. Actual Python/Expo/MySQL dependency compatibility, DB authentication and phone testing remain to be verified. Use current official framework setup guides and pin versions after testing; do not assume installed MySQL folder name equals version. Keep Android 13 device support by checking actual minSdk.

After P0.6 scaffolding, start the liveness API from the repo root. `/api/v1/health` checks the API process and needs no DB credentials, JWT secret or OTP secret.
```powershell
cd backend
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
In P0.7, copy `.env.example` to the root `.env` and supply DB credentials for development and tests. Backend settings load the root `.env` by a deterministic path and prefer explicit environment overrides. Provision separate restricted accounts and databases through local MySQL administration, set passwords privately and use SQLAlchemy `URL.create` to handle special characters. Run `python -m alembic upgrade head` from `backend/` with the project venv and explicit test database settings for the migration smoke test. Test runs must never fall back to the dev database. Keep MySQL local to the laptop.

P0.7 adds `/api/v1/ready` to check required runtime dependencies, starting with the MySQL connection. It returns 200 when ready and 503 when a required dependency is unavailable. Liveness remains available during a DB outage. Require `JWT_SECRET` when Phase 1 auth is introduced and `OTP_HMAC_SECRET` when Phase 4 handover verification is introduced. Optional routing, remote push and simulation stay disabled unless explicitly enabled and configured.

Second terminal, after scaffolding:
```powershell
cd mobile
npm ci
npx expo start
```
Select compatible Expo SDK and package versions using official Expo docs; `npm ci` is for a committed lockfile. For physical phone testing, use Expo Go initially on trusted Wi-Fi if SDK supports it. For backend connectivity, prefer USB `adb reverse tcp:8000 tcp:8000` and `http://127.0.0.1:8000` when supported by the app; otherwise use the laptop's LAN IPv4 and bind Uvicorn to `0.0.0.0` on a trusted private network only, with scoped firewall permissions. Do not disable firewall or expose port 3306. Set `EXPO_PUBLIC_API_BASE_URL` in `mobile/.env.local`; it is a public URL, never a secret. Android cleartext HTTP may require development-only configuration; use HTTPS for deployed builds. Test actual device communication rather than assuming localhost on phone refers to laptop. Use Expo development builds for native libraries/push if required, with compatible JDK/SDK and physical device. No global Expo CLI required.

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

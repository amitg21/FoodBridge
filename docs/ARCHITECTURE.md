# FoodBridge architecture

FoodBridge connects donor and recipient organisations through a direct-pickup workflow. Donor owners save a location and publish donations. Verified recipient organisations reserve one whole donation per pickup. A donor-issued code confirms the handover. The showcase runs on synthetic data and supports both local development and a hosted Android demo.

## System boundaries

```mermaid
flowchart TD
  A[Android app] <-->|HTTPS JSON| B[FastAPI]
  B --> C[Organisation and pickup services]
  C --> D[(MySQL)]
  C --> E[Photon place search]
  A --> F[OpenFreeMap tiles]
```

- The Expo Router app separates the authentication and role-specific screens. The `mobile/components` modules render the workflows. The `mobile/services` modules handle typed API calls, session state, scoped reads, and mutation recovery.
- FastAPI exposes `/api/v1`. Endpoint handlers validate requests and delegate to `backend/app/services`. SQLAlchemy sessions define transaction boundaries, and Alembic revisions define the database schema.
- In the hosted showcase, Railway exposes the API over HTTPS and MySQL stays on the private network. The API uses a DML-only account. A separate forward-only operator command handles schema migration. Hosted connections close when returned to avoid holding idle database sessions. [Railway runbook](RAILWAY_DEPLOYMENT.md)
- The signed Android build renders maps with MapLibre and OpenFreeMap. Expo Go uses `react-native-maps`. Both use the same discovery and eligible pickup data, and both keep the list available when map tiles fail. Pickup directions open Google Maps using the authorised destination. [Android release notes for maintainers](ANDROID_APK_HOSTED_PLAN.md)

## Identity and privacy

An account’s global role and organisation membership are checked by the backend on every protected operation. Donor owners can publish after confirming a location. Recipient owners also need administrator approval before browsing and reserving. Verification decisions compare the expected status and version under an organisation lock. A decision increments the version and records its audit event in the same transaction.

Passwords use Argon2id. Short-lived access tokens stay in app memory, and Expo SecureStore holds the refresh token and its API origin. Refresh tokens rotate. Concurrent requests coordinate refresh, and a session change invalidates results from the previous account. The server applies current account and membership checks even when a token has yet to expire.

The discovery service applies the saved origin, city, radius, and eligibility rules on the server. Recipient discovery can apply a meal-type filter. Markers show an approximate area, and the map and list share the same results. Recipient organisations opt into donor discovery. Place search uses Photon, with manual pin placement available on the same screen.

The assigned pickup participants can access authorised pickup details during the active hold. A participant can opt to share their organisation phone number with the other participant. A new saved location is used for future donations. Published listings and existing pickups keep their original location record.

## Reservation and handover

```mermaid
sequenceDiagram
  participant R as Recipient
  participant D as Donor
  participant A as FastAPI
  participant M as MySQL
    R->>A: Reserve donation
    A->>M: Lock listing and commit exclusive hold
    D->>A: Generate pickup code
    A-->>D: Return the current code
    R->>A: Confirm pickup with code
    A->>M: Consume code and close donation
    A-->>R: Return completion receipt
```

- A donation stores one or more food items, an optional photo, a deadline, and its pickup location. The first reservation freezes the listing’s editable fields and captures the pickup snapshot. An active hold belongs to one recipient organisation. Cancellation and expiry release an eligible hold once.
- Reservation and confirmation acquire row locks in a stable order. The server checks current access and expiry before each write. Successful confirmation updates the reservation and donation, consumes the code, and writes the audit record and applicable idempotency receipt together.
- The donor app keeps an issued code only in account-scoped process memory. Display after navigation, foregrounding, or a return to that account requires fresh server validation of the same issuance and expiry. Completion, expiry, reissue, confirmed access loss, or termination clears the retained copy.
- Organisation Home totals and history use committed pickup records. The server evaluates active counts against its UTC clock. The app reloads on focus, foregrounding, and manual refresh. A failed read can preserve a safe same-account view, and writes require a working connection.

## Runtime and checks

- `/api/v1/health` checks the API process. `/api/v1/ready` checks the configured dependencies. Hosted readiness checks the database identity and schema as well as authentication and pickup-code configuration.
- Local development uses the root `.env` and a native MySQL service on Windows. Use the dedicated `foodbridge_test` database for tests that exercise Alembic, transactions, and concurrency. The sample settings are in the [.env template](../.env.example).
- The mobile and backend test suites cover role checks, discovery, reservation and confirmation, recovery, and migration compatibility. The [API contract](API.md) and [database contract](DATABASE.md) include the active schema and legacy contracts retained for existing data.

[Architectural decisions](DECISIONS.md) · [Archived requirements and checkpoint records](https://github.com/amitg21/FoodBridge/tree/42ae8dad817b46552cead0bb0240531b16c409bc)

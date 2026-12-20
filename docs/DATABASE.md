# FoodBridge — database contract

MySQL with InnoDB, utf8mb4, SQLAlchemy and Alembic. Verify actual installed server version; use supported MySQL features and explicitly test constraint enforcement. All timestamps UTC (DATETIME(6), serialized with Z). IDs use UUID strings CHAR(36) initially; integer servings; money not modeled. Coordinates DECIMAL(9,6) with valid range. Enum-like values validated by schemas and DB constraints where supported. Index all FKs; use restrictive deletes for historical records, deactivate rather than delete. Do not store real personal data for demo.

Development and disposable MySQL reached revision `0008` for Checkpoint 2. The development upgrade preserved 244 rows across ten application tables and passed the backup completeness and SHA-256 checks. Recipient request tables remain in use for compatibility. The planned matching, collector and notification tables below describe the historical request-driven design. [Accepted migration results](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_2.md#accepted-development-migration)

Development and disposable MySQL reached `0009` for Checkpoint 3 with no Alembic schema differences. The development upgrade preserved 293 rows across all 11 original application tables, including three reservations and their pickup snapshots. Both OTP tables started empty. Protected backup and SHA-256 verification passed, and backup restoration remains untested. [Checkpoint 3 evidence](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_3.md#accepted-native-and-physical-evidence) · [Approved requirements matrix](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

Development and disposable MySQL reached `0010` for Checkpoint 4 with clean Alembic comparisons. The guarded development upgrade preserved 417 rows across 13 original tables and verified the protected backup coverage and SHA-256. [Checkpoint 4 evidence](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_4.md)

The `v0.4.0` local showcase uses schema revision `0013`. The final disposable MySQL run reported a clean Alembic comparison. The `app` and `test` migration targets guard the dedicated local schemas. The hosted operator CLI selects target `showcase` on a fresh `foodbridge_showcase` schema. It verifies the private MySQL endpoint and authenticated migration identity and supports forward upgrade, head verification and schema comparison. The API has a separate DML-only account and leaves no pooled idle connections. [Checkpoint 5 acceptance](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_5.md) · [Railway runbook](RAILWAY_DEPLOYMENT.md)

The owner confirmed D3's Windows test schema at `0013`. D4 verified a fresh private Railway MySQL 8.4.13 schema at `0013`, the effective separate grants, and a locked migration account after the upgrade. The hosted workflow passed, and active and completed records were visible after the API redeploy. [D4 acceptance](RAILWAY_DEPLOYMENT.md#d4-acceptance-on-railway-trial)

## Checkpoint 5 whole donations

Revision `0011` adds ordered `donations.food_items` JSON for synthetic donations. The array has one to ten objects with a name and optional category. A whole donation uses a null legacy name, category and total. Legacy counters stay zero on new listings and are used only by legacy data and compatibility handlers. New reservation rows have no serving quantity. The generated `whole_slot` is one for new active or completed reservations. Unique `(donation_id, whole_slot)` guards the complete listing across all recipients and allows terminal cancellation and expiry records to coexist.

The service locks the listing before reserving, cancelling or completing it, while maintaining the existing organisation and pickup lock order. Reservation first freezes the content and pickup destination. Cancellation releases the slot atomically and expiry persists the terminal state. OTP verification consumes the issuance, marks the reservation `COMPLETED`, closes the listing and saves the receipt in one transaction. Exact replay returns the original receipt. Home counts committed completed reservation IDs for the scoped organisation.

The migration updates the schema without rewriting existing rows. Old synthetic listings remain outside new discovery. Their already-booked pickups retain their original OTP, cancellation and history behaviour. Existing declaration and request contracts retain their fields. Development downgrade is blocked. Disposable downgrade also stops if whole-donation rows are present. [Upgrade and acceptance](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_5.md#upgrade-existing-schemas-to-0011)

Revision `0012` adds nullable `donations.photo_jpeg` (`MEDIUMBLOB`) for the sanitised JPEG attached at publication. The database has one photo per donation. The ORM defers the column to keep list and history queries lightweight. The disposable downgrade stops when photos are present.

Revision `0013` adds nullable `organisations.pickup_contact` (`JSON`) for the optional contact name, international phone, email and phone-sharing preference. Existing organisations start with no contact settings and sharing off. Profile writes replace the settings in one transaction under the organisation lock. The ORM loads this value only during contact and authorised pickup detail reads. The disposable downgrade stops when contact settings exist.

## Checkpoint 3 direct handover transactions

Revision `0009` keeps `reservations.status` at `VARCHAR(9)` with its existing collation and expands the lifecycle check. A completed row requires `created_at <= ended_at < expires_at`. The active-slot calculation and historical cancellation and expiry constraints still apply. The new issuance table holds the code HMAC, reservation-scoped repeat tag, issuer, verification versions, validity window and terminal markers. A generated nullable slot permits one outstanding issuance. Attempts reference the issuance and reservation and record a mismatch or completion. Completed attempts reference the completion audit event. Directed indexes bound the rolling-budget queries. Existing idempotency rows reference issue or attempt records and contain only protected request digests and safe IDs.

Acquire actor, membership, both organisations in UUID order, donation, reservation and then the outstanding issuance. Recheck versions, eligibility and server time under the governing locks. Verification transfers the reserved quantity to completed servings, consumes the issuance, updates `ended_at` and commits the audit, attempt and receipt in one transaction. A wrong code commits its attempt and reference before the route emits the error. Exact authorised replays perform no second transfer or budget charge. Cancellation and expiry invalidate the outstanding code in their release transaction. A freshly issued code lasts at most five minutes and never beyond pickup expiry. Count at most five mismatches and three issuances in the rolling interval `(now − 15 minutes, now]`. The fifth wrong answer commits its charge and fills the attempt budget. Reissue preserves the budget, and the stable key preserves digest checks and repeat prevention across restarts.

Completion leaves donation lifecycle unchanged for both partial and full pickup. Remaining active reservations keep their holds, and current availability determines discovery. The first reservation's pickup snapshot remains immutable and the permanent donation edit restriction still applies. Both organisation histories expose completion without precise pickup details. [Migration and acceptance](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_3.md)

The donor's active view selects future, open listings with available or reserved servings. History selects the remaining listings, including fully completed, expired, cancelled and closed ones. Both views apply their predicate before counting and paging. Retained OTP digits exist only in the mobile app's account-isolated process memory. A fresh status read confirms an existing issuance without changing its stored expiry or charging the issue budget.

## Checkpoint 2 direct reservation transactions

Revision `0008` adds nullable `donations.pickup_snapshot` and the InnoDB `reservations` table. The revision adds no seed rows or backfill. A reservation records `donation_id`, `recipient_org_id`, `servings`, `status`, `expires_at`, `ended_at`, and UTC creation and update timestamps. Both foreign keys restrict deletion. The generated nullable `active_slot` and unique `(donation_id, recipient_org_id, active_slot)` protect the one-active-reservation invariant while retaining terminal history. Serving, window and status checks guard individual rows.

The immutable snapshot holds the agreed fictional location label and address. Its presence permanently locks synthetic donation edits while leaving the reusable saved location editable. All reservations for a donation inherit its frozen deadline. Checkpoint 2 creates `ACTIVE` rows and permits transitions to terminal `CANCELLED` or `EXPIRED`, each of which releases that row's serving quantity once. The reserved counter matches the sum of persisted active reservations. Reserved and completed are nonnegative, and their sum cannot exceed total. The available balance is total minus reserved minus completed. The completed counter has no writer in this checkpoint.

Reservation mutations reload and lock the actor and membership, then lock the donor and recipient organisations in sorted UUID order. Creation locks the owned location next. All paths then lock the donation before reservation rows. Existing donor mutations lock their organisation and owned locations before the donation. Verification changes take the relevant organisation lock. Reservation writes use locking reads and `READ COMMITTED` to recheck current state and limit range locks. Each transition applies an arithmetic delta, records a sanitised audit event and writes any receipt in the same transaction. Creation receipt retention extends through the deadline plus 24 hours. Expiry events have no actor.

A pickup list read triggers one expiry transaction. It picks one due donation using the expiry index, locks that donation first, and releases at most 25 reservations using the donation and deadline index. It takes no organisation locks and expires pickups for suspended participants. Elapsed active rows project as expired immediately. For tracked donations at or past their deadline, donor quantity reads show zero effective reserved servings while physical cleanup catches up. The arithmetic balance remains visible, and the listing is closed to new reservations. The sweep never corrects counters from an unlocked aggregate. [Verification and migration procedure](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_2.md)

## Tables (logical schema; add migrations by phase)
All tables include `id` UUID PK unless noted; mutable records include `created_at`, `updated_at`.

| Table | Fields and constraints |
|---|---|
| users | email_normalized VARCHAR(254) UNIQUE, display_name, password_hash, role DONOR/RECIPIENT/COLLECTOR/ADMIN, is_active defaults to true |
| organisations | name, type DONOR/RECIPIENT, verification_status PENDING/VERIFIED/REJECTED/SUSPENDED defaults to PENDING, verification_version INT UNSIGNED NOT NULL DEFAULT 0, verified_by FK users nullable, verified_at nullable |
| organisation_members | user_id FK users, organisation_id FK organisations, membership_role OWNER/MEMBER, UNIQUE(user_id,organisation_id); one active org per donor/recipient user in MVP enforced by service |
| locations | organisation_id FK, label, address_private, latitude, longitude; precise fields restricted |
| refresh_sessions | user_id FK, token_digest BINARY(32) UNIQUE, expires_at, revoked_at nullable, rotated_from nullable unique FK to refresh_sessions |
| donations | donor_org_id FK, location_id FK, food_name, category, total_servings, reserved_servings DEFAULT 0, completed_servings DEFAULT 0, preparation_at, collection_deadline, lifecycle OPEN/CLOSED/EXPIRED/CANCELLED; optional image reference later |
| food_safety_records | donation_id UNIQUE FK, storage_requirement, handling_declaration, allergen_codes JSON, allergens_known boolean, donor_attested_at; declarations not certification |
| food_requests | recipient_org_id FK, location_id FK, requested_servings, capacity_servings, reserved_servings DEFAULT 0, completed_servings DEFAULT 0, urgency LOW/MEDIUM/HIGH, accepted_categories JSON, supported_storage JSON, excluded_allergens JSON, availability_start, availability_end, max_distance_km, lifecycle OPEN/CLOSED/EXPIRED/CANCELLED |
| allocations | donation_id FK, request_id FK, allocated_servings, state, score DECIMAL, score_breakdown JSON, algorithm_version, offer_expires_at, accepted_at, completed_at, reason_code nullable; multiple rows per pair allowed for different offers |
| collection_tasks (later) | allocation_id UNIQUE FK, collector_id FK users, status ASSIGNED/ACCEPTED/IN_TRANSIT/DELIVERED/EXCEPTION/CANCELLED, assigned_by FK, timestamps |
| handover_otps | allocation_id FK, purpose DIRECT/PICKUP/DELIVERY, issuer_user_id FK, code_digest, expires_at, attempts, consumed_at nullable, invalidated_at nullable, created_at; service guarantees one current code per allocation/purpose |
| otp_rate_limits | allocation_id FK, purpose, window_start, issued_count, failed_count, locked_until; UNIQUE(allocation_id,purpose); persists across OTP reissues |
| notifications (P4.6) | user_id FK, event_key, title, message, resource_type, resource_id, created_at, read_at nullable; NULL means unread; UNIQUE(user_id,event_key) |
| device_tokens (Phase 6) | user_id FK, token protected, token_fingerprint UNIQUE, platform, enabled, last_seen_at |
| status_history | allocation_id FK, actor_user_id nullable for system, from_state, to_state, reason_code, created_at |
| audit_logs | actor_user_id nullable FK users, action, entity_type, entity_id, sanitized_metadata JSON, created_at |
| idempotency_keys (P1.3) | user_id FK, operation, key digest BINARY(32), request_digest BINARY(32), safe_result_reference, expires_at; UNIQUE(user_id,operation,key); verification references an audit event |
| simulation_runs (isolated) | seed, configuration JSON, generator_version, started_at, status |
| benchmark_results (isolated) | run_id FK, algorithm, algorithm_version, allocated_servings, demand_fulfilled, distance_proxy, runtime_ms, metadata JSON |

`locations` is created in P1.1. Phase 2 adds `donations.location_id` and `food_requests.location_id` foreign keys to the existing table. `food_requests` supports one open request per recipient/location in MVP. Enforce by locking recipient/location before checking/inserting; do not rely on a non-locking query. Only accept requests with positive integer demand and capacity, capacity <= demand (effective capacity may be lower). Categories and storage values are explicit controlled codes; empty/unknown values must not silently pass eligibility. Record allergen unknown explicitly.

## Relationships
```mermaid
erDiagram
 USERS ||--o{ ORGANISATION_MEMBERS : joins
 ORGANISATIONS ||--o{ ORGANISATION_MEMBERS : has
 ORGANISATIONS ||--o{ LOCATIONS : owns
 USERS o|--o{ ORGANISATIONS : verifies
 USERS ||--o{ REFRESH_SESSIONS : holds
 REFRESH_SESSIONS o|--o| REFRESH_SESSIONS : succeeds
 USERS o|--o{ AUDIT_LOGS : acts
 ORGANISATIONS ||--o{ DONATIONS : posts
 ORGANISATIONS ||--o{ FOOD_REQUESTS : requests
 DONATIONS ||--|| FOOD_SAFETY_RECORDS : declares
 DONATIONS ||--o{ ALLOCATIONS : supplies
 FOOD_REQUESTS ||--o{ ALLOCATIONS : receives
 ALLOCATIONS ||--o{ HANDOVER_OTPS : verifies
 ALLOCATIONS ||--o| COLLECTION_TASKS : assigned
 ALLOCATIONS ||--o{ STATUS_HISTORY : records
```

### P1.1 identity rules

- The schema keeps its default collation. `email_normalized` and the role, type, and verification-state columns use `utf8mb4_0900_bin`. P1.2 uses the same normalizer for registration and login, trimming surrounding whitespace and lowercasing the address while preserving dots and plus suffixes. Email uniqueness compares the resulting complete string exactly.
- Database checks enforce canonical uppercase roles and states and coordinate bounds. Foreign keys use restrictive deletes. MySQL reflects each primary key as `PRIMARY`. Timestamp defaults use UTC at microsecond precision, and ORM updates refresh `updated_at`. Any direct SQL update must set it explicitly where applicable.
- A refresh session may have one successor. Multiple initial sessions can have a null predecessor. P1.2 handles atomic rotation, same-user lineage, expiry and revocation, and stores only a 32-byte digest. It applies Argon2id and persists the password hash.
- P1.3 uses an atomic service transaction to enforce one active organisation per donor or recipient, matching user and organisation roles, and admin-only verification. Own-organisation members and explicitly authorized admins can manage locations within their scope. An authorized assigned participant receives precise pickup details only through the relevant accepted or assigned allocation. Keep exact details out of public and pre-assignment responses.
- Audit writers must construct metadata from an allowlist and exclude credentials, tokens and their digests, and private pickup information. Append-only audit writes are an application policy. The existing runtime database account has schema-scoped UPDATE and DELETE, so database privileges do not enforce append-only audit history.

### P1.2 authentication transactions

Registration inserts the account and sanitized audit event atomically. The unique normalized email index decides concurrent conflicts. Login checks the password before taking a write lock, then reloads the account and confirms the hash and active status under that lock before inserting a session.

Refresh and logout lock the user row first, then use current reads of that user's session rows. Rotation revokes the predecessor and inserts the successor in one transaction. Every successor inherits the first session's absolute expiry. Reuse or logout follows that token's same-user descendants and revokes any active leaf. Replay revocation and its audit event commit before the API returns 401. Successful registration, login, rotation and logout also write sanitized audit events with internal IDs only. Any future cleanup job must preserve the lineage until the family expires. P1.2 uses revision `0002` with the existing runtime grants.

### P1.3 onboarding and verification transactions

Onboarding locks the authenticated user before checking membership. The organisation and its OWNER row commit together. A membership reserves the user's one organisation slot regardless of verification status. Future membership writers must take the same user lock.

Verification locks the admin row before looking up the key and then locks the target organisation for a new decision. Revision `0003` adds one table with the actor foreign key, inline indexes and a 24-hour logical expiry. Only the key digest and normalized request fingerprint are stored. The decision, audit event and audit reference commit in the same transaction. Revision `0004` adds a per-organisation version used with the expected status under the same organisation lock. Existing rows initialize to 0. A successful new decision increments the version and records it in the associated audit event. Existing timestamps, actors, audit events, and idempotency rows are preserved. Replays reconstruct the original decision from its audit event using the original actor, timestamp and version. Pre-`0004` events use 0 as the migration baseline and keep their original digest and expiry. Expired keys are replaced when explicitly reused. Unreused expired rows remain until a future cleanup job. The referenced audit event must remain available for the replay window.

## Quantity invariants and locks
`donation_available = total_servings - reserved_servings - completed_servings`.
`request_available = min(requested_servings, capacity_servings) - reserved_servings - completed_servings`.
All counters nonnegative; sums cannot exceed total/effective capacity. Capacity applies to the entire request window; a new request is needed for a new capacity window. DB CHECK constraints where supported, plus service validation and tests. Reservation states: OFFERED, ACCEPTED, PICKUP_ASSIGNED, IN_TRANSIT, EXCEPTION. Terminal release: REJECTED, CANCELLED, EXPIRED before collection. COMPLETED moves reservation to completed exactly once. EXCEPTION retains reservation until explicit audited resolution; no automatic reuse.

Transaction pattern: lock affected donation rows sorted by ID, then request rows sorted by ID, then allocation rows sorted by ID, then task/OTP/rate/idempotency rows as applicable. Use consistent ordering across workflows; never call remote API while holding locks. Re-read state, time, eligibility, quantities and ownership; insert/update guarded rows, counters, status/audit/inbox atomically. Retry deadlocks only with bounded idempotent logic. Use idempotency key for offer creation and state transitions; same key+same digest returns safe prior result, different digest returns 409. OTP issue is intentionally non-replayable; retry requires controlled reissue and invalidates old code, rate counters persist. OTP verify can replay completion response without consuming again. Avoid committing incomplete transactions; persist failed attempt counters even on verification failure.

Acceptance locks and validates the unexpired `OFFERED` allocation, its existing reservation on both donation and request, ownership and current eligibility. Transition to `ACCEPTED` with reserved and completed counters unchanged. Unreserved supply, demand and capacity may each be zero because the allocation already holds its servings. The MySQL integration test in P3.4 must accept an offer reserving the donation's entire available balance and prove that retries leave one acceptance and unchanged counters.

Persist inbox rows from P4.6 together with the corresponding allocation state change. A rollback leaves no inbox row, and a retry uses the same event key for the same user and event. Read/unread updates are scoped by user and only affect `read_at`. Any Phase 6 Expo Push dispatch occurs after commit.

Recommended indexes: donations(lifecycle,collection_deadline), requests(lifecycle,availability_end), allocations(donation_id,state), allocations(request_id,state), allocations(state,offer_expires_at), notifications(user_id,read_at,created_at), status_history(allocation_id,created_at), refresh_sessions(user_id,expires_at), OTP(allocation_id,purpose,created_at). Measure before adding spatial indexing. Use composite constraints or service checks to ensure location belongs to resource org. No raw public DB access.

## Migration and data setup
P0.7 adds Alembic, DB credentials, readiness and a migration smoke test. Revision `0001` records the baseline in `alembic_version`. The existing `.env.example` names are `foodbridge_dev` for development and `foodbridge_test` for the isolated migration tests. The `foodbridge_app` runtime account has schema-scoped data privileges only. Run development migrations using `foodbridge_migrate` and use `foodbridge_test` for test migrations. See the [Windows MySQL setup](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/README.md#configure-local-mysql-for-p07) for exact grants and commands.

### Revision 0005 supply and demand

Revision `0005` follows `0004` and creates `donations`, `food_safety_records`, and `food_requests`. All three tables use InnoDB and inherit the schema's default utf8mb4 collation. The controlled scalar columns use `utf8mb4_0900_bin`. Each table has a `CHAR(36)` UUID primary key and UTC `DATETIME(6)` creation and update timestamps. The ORM generates UUIDs, and MySQL initializes both timestamps with `UTC_TIMESTAMP(6)`. The ORM refreshes `updated_at` on updates. Direct SQL writers set it explicitly.

The local acceptance run on 2026-12-05 verified revision `0005` on development and disposable test MySQL 26.10.0 with the existing grants. The three new tables matched their approved definitions and were empty immediately after migration. The pre- and post-migration counts and checksums matched across all seven Phase 1 tables before writers restarted, preserving 66 records. [Accepted migration results](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/P2_1_DEVELOPMENT_MIGRATION.md#accepted-result-2026-12-05)

| Table | Database guarantees |
|---|---|
| `donations` | Positive signed `INT` total servings. Reserved and completed servings default to zero, stay nonnegative and sum to at most total servings. Preparation strictly precedes the collection deadline. Food name is required, up to 160 characters. Category and lifecycle use bounded codes. |
| `food_safety_records` | A unique, restrictive `donation_id` FK allows at most one declaration per donation. Storage is controlled, handling text is required and at most 500 characters, and `allergens_known` is explicitly 0 or 1. A declaration with unknown allergens requires an empty list. `donor_attested_at` is required and UTC. These records contain donor declarations. |
| `food_requests` | Positive signed `INT` demand and capacity, with capacity at most demand. Reserved and completed servings default to zero, stay nonnegative and sum to at most capacity. Availability start strictly precedes end. Urgency and lifecycle use bounded codes. `DECIMAL(8,3)` supports a positive stored distance of 0.001 through 99999.999 km. Any operational radius policy belongs to a future task. |

Lifecycle defaults to `OPEN`. Scalar checks require exact values, and the native JSON list columns use inline `JSON_SCHEMA_VALID()` checks for bounded arrays of distinct strings from the approved vocabularies. Category and storage capability arrays require entries. Allergen arrays can be empty, with semantics defined in the [API contract](API.md#supply-and-demand-input-contracts). SQL `NULL` and JSON `null` are rejected for all four arrays. Typed input validation rejects numeric coercion and overprecision before values reach MySQL.

Organisation and location foreign keys enforce each parent's existence, and restrictive deletion preserves references. **Two independent foreign keys cannot establish location ownership.** P2.2 and P2.3 must lock the actor, organisation and location in that order, confirm roles and verification, then confirm the locked location belongs to that organisation before writing. They must return the same response for missing and out-of-scope locations. The existing `locations` schema stays intact. P2.2 also owns creating a donation and its required declaration in the same transaction and setting attestation time from the server clock.

`food_requests.open_slot` is a virtual column containing 1 for `OPEN` and SQL `NULL` otherwise. The unique key `uq_food_requests_open_slot (recipient_org_id, location_id, open_slot)` enforces ADR-16 and allows multiple historical requests of each terminal status. P2.3 still locks the recipient organisation and location before checking and inserting. A request remains in the slot after its window ends if its lifecycle still reads `OPEN`. Time checks make it ineligible immediately. P2.5 owns the lifecycle transition that frees the slot. Keep the recipient FK index explicit and independent of the virtual-column unique key. Inline lifecycle/time indexes cover the deadline and availability-end queries.

The existing migration and test grants cover inline DDL and related FK references. The disposable test account also needs its existing `DROP` grant for downgrade and the prior table-scoped `ALTER` on `organisations` for the `0004` regression. Revision `0005` permits downgrade only through an authenticated online disposable test target using `-x target=test -x disposable=yes`. See the [separate development runbook](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/P2_1_DEVELOPMENT_MIGRATION.md) for approvals, preflight and verification.

### Revision 0006 optional preparation time

Revision `0006` changes only `donations.preparation_at` to nullable `DATETIME(6)`. It preserves stored microseconds and uses no backfill. The original enforced check continues to reject a known preparation time at or after the pickup deadline. MySQL accepts the unknown check result when preparation is null. The API still requires a future deadline and a complete donor declaration. A known preparation time must be at or before the server clock. Only the guarded disposable test schema may downgrade, with strict SQL mode and no null preparation values. [Migration and privilege review](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/P2_4_OPTIONAL_PREPARATION_MIGRATION.md)

### Revision 0007 listing kind

The additive revision records `DECLARED` or `SYNTHETIC` on each donation. Existing rows read as `DECLARED`. A synthetic row must have null preparation, and its publication creates no food safety record. Declared reads and mutations still fail closed when a required declaration is missing. No earlier migration or row is removed. [Checkpoint 1 procedure](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_1.md)

### P2.4a owned location discovery

Location discovery uses the existing `ix_locations_organisation_id` index to restrict the count and page to the organisation resolved from matching membership. The database can sort that organisation's rows by `created_at DESC, id DESC`. The existing index supports the scoped lookup. No index change is needed for this checkpoint.

The service opens a fresh `REPEATABLE READ` transaction before loading the active account and membership. The count and page use the same snapshot. The page query selects only `id` and `label` and uses bounded limit and offset values. Listing writes no business records or audit events.

The accepted native MySQL run passed the concurrent insertion test. The in-flight page and count saw the same snapshot, and a subsequent read saw the committed location. The disposable schema stayed at revision `0005`. [Acceptance results](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/P2_4A_LOCATION_ACCEPTANCE.md#accepted-result-2026-12-06)

### P2.2 donation transactions

Mutations lock the actor and current membership, organisation, applicable locations in UUID order, donation, then declaration. Under the organisation lock a scoped lookup discovers the current location. The donation lock confirms that location before applying any change. This order serializes against organisation suspension and location writes and supports current reads after waiting on locks. Any mutation snapshot used for ID or key lookup begins after the actor and organisation guards. Listing uses one repeatable-read transaction for scope, count and page. The ORM session sets isolation before any query in that transaction.

The existing `idempotency_keys` row scopes a hashed key to the actor and operation `donation.create` or `donation.cancel`. A canonical request digest binds the organisation and, for cancellation, the target donation UUID. Creation canonicalizes UTC dates and allergen set ordering before hashing. The safe reference points to the committed creation or cancellation audit event. Its actor, action, entity, organisation, lifecycle and timestamp are validated before making a receipt. Receipt data uses existing audit fields. Creation shares one UTC timestamp across the donation, declaration, attestation and audit row. Cancellation shares one across donation `updated_at` and the audit row. Failed writes roll back state, timestamps, audit and key together. Phase 1 verification keeps its own replay contract and key namespace.

The user-run P2.2 suite passed 50 donation integration tests on MySQL 26.10.0, including rollback, receipt replay and concurrent writes. The disposable schema remained at `0005 (head)`, and Alembic found no new upgrade operations. [Acceptance results](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/P2_2_DONATION_ACCEPTANCE.md#accepted-result-2026-12-05)

### P2.3 recipient request transactions

Request writes lock the actor, membership, recipient organisation, distinct locations in UUID order and request. The organisation lock serializes writes against verification changes. Simple foreign keys enforce parent existence. The service validates ownership of the applicable locked locations. A fresh create or move checks the generated OPEN slot with a locking current read. The existing unique index remains the final guard. Only a duplicate-key violation for `uq_food_requests_open_slot` becomes `OPEN_REQUEST_CONFLICT` after rollback.

Both future and already-started windows occupy the slot once created. An elapsed OPEN row retains it until P2.5 transitions the lifecycle. Cancellation releases the slot through the same update and preserves counters. PATCH and cancellation currently require zero reserved and completed servings. Phase 3 will revisit these checks when reservation history exists.

The request row and mutation audit event use one explicit UTC timestamp. For create and cancellation, the audit event is the immutable receipt reference in the actor-scoped idempotency record. All three persist in one transaction. An exact creation retry checks the saved request's current scope, including after a move. The service locks the submitted and current locations in one sorted pass on candidate replays, so an expiry during that wait can follow fresh-action rules under the appropriate locks. Reads use a consistent snapshot for list scope, count and page.

Distance stays in `DECIMAL(8,3)`. The API validates JSON token precision before canonicalizing valid distances to scale three. Compatibility arrays are sorted after validation and order alone does not change request history. P2.3 uses revision `0005` and the existing accounts and schema.

The user confirmed that the local MySQL regression and disposable-schema revision and comparison checks passed. The live API smoke test verified slot conflicts, location changes, cancellation and slot reuse against the development schema. [Acceptance results](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/P2_3_REQUEST_ACCEPTANCE.md#accepted-result-2026-12-06)

Revision `0002` adds the six P1.1 tables over `0001`. P1.3 revision `0003` adds `idempotency_keys` over `0002`. The migration account needs the existing `CREATE` and `REFERENCES` grants, along with the existing grants for the Alembic revision record. The disposable test account also needs its existing `DROP` grant. Revision `0004` needs `ALTER`, `CREATE` and `INSERT` on `organisations`. Existing schema grants already cover `CREATE` and `INSERT`. A database administrator can add only table-scoped `ALTER` for the test and migration accounts after checking their current grants. The migration and test suite do not administer grants. The final Windows P1.5 review confirmed both schemas at `0004 (head)` and verified that `foodbridge_app` retains only `SELECT`, `INSERT`, `UPDATE` and `DELETE` on `foodbridge_dev` with no active role or schema-change privileges. Phase 2 adds donations, requests and safety records, reusing `locations`. Phase 3 adds allocations and history. Phase 4 adds OTP, rate limits and the notifications table in P4.6. Phase 5 adds collections. Phase 6 adds device tokens for optional remote push. Phase 7 adds isolated simulation tables if persistence is needed. Never reset existing development MySQL data. Test migrations against the dedicated disposable test schema. Seed scripts must explicitly check the demo or test target. Verify server version and connector support with an authenticated local connection.

### Recovering from a partially applied migration

MySQL DDL can commit statement by statement. A failed upgrade can leave identity tables present while `alembic_version` still says `0001`. Stop the upgrade and record the failing statement and error. Verify the authenticated target, revision, and existing tables. Compare `SHOW CREATE TABLE` for every existing table with the revision SQL, and check whether any of those tables hold data.

On the disposable test schema, confirm that any leftover objects belong to the failed revision and contain no data. Remove only confirmed leftovers in reverse dependency order after review, then rerun the migration checks. On development, retain all data and use a reviewed forward repair after capturing a backup. Have the migration operator verify all six tables, constraints, and indexes before reconciling the revision marker. Avoid blind retries or stamping a partially migrated schema. Revision `0002` only permits downgrade with `-x target=test -x disposable=yes`.

When a `0003` upgrade reports an error, inspect the `idempotency_keys` table and revision marker. Compare the column definitions, indexes and foreign key with the migration before retrying. Downgrading `0003` deletes the idempotency table and requires `-x target=test -x disposable=yes`.

If a `0004` upgrade reports an error, check the revision marker and `SHOW CREATE TABLE organisations` with the dedicated migration account. Compare the column with the migration before retrying. If the column is already present and correct while the marker remains at `0003`, follow the recovery procedure above to reconcile the marker. Downgrading `0004` drops the version column and is limited to the disposable test target.

If a `0005` upgrade reports an error, retain the recorded error, stop writers and inspect the revision marker, definitions and row counts of `donations`, `food_safety_records` and `food_requests`. The revision refuses to start when any of the three tables already exists at its entry point. Follow the [reviewed forward recovery procedure](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/P2_1_DEVELOPMENT_MIGRATION.md#partial-ddl-recovery) before retrying.

## Checkpoint 4 geography

Revision `0010` extends `0009` additively. The versioned synthetic catalog has two cities, five coarse areas and ten selectable sites. A site supplies the canonical fictional address and six-decimal coordinates. Owned locations reuse their existing private fields and gain a nullable fixture reference and a coarse-publication flag that defaults to false. The `(organisation_id, id)` unique key supports the primary association's composite ownership foreign key.

`organisation_primary_locations` has at most one row per organisation. The row stores an owned location ID, submission time, review state and the current review version. With no row, a verified organisation is `LEGACY_UNMAPPED` and other statuses are `NOT_SUBMITTED`. A material submission records `SUBMITTED` and increments the organisation's verification version. Administrator decisions revalidate the exact current version and canonical location, and update the organisation and review row atomically. Reinstating a suspended organisation with its still-valid approved place and reconsidering a rejected submitted place use the existing versioned administrator decision. A suspended correction keeps the organisation suspended. Material changes are blocked by active future-deadline reservations held by either role. Primary label and publication changes do not themselves trigger reverification.

`pickup_geo_snapshots` has at most one row per donation. The reservation transaction inserts it together with the accepted text snapshot on the first successful mapped reservation. It freezes the coarse area, exact destination, guidance and external-handoff flag. The server derives geography from the current owned pickup place before booking and from the snapshot afterward. A prior text snapshot without a geography row stays text-only. The migration adds no associations or pickup destinations for existing rows.

Checkpoint 5's movable pins reuse revision `0010`. The first real pin save creates the internal `real` geography reference if needed, and each saved pin creates a private organisation-scoped entry in `geo_fixture_sites` within the location transaction. Real discovery calculates coarse markers from the saved points and leaves the historical demo catalog intact. Moving a saved pin can remove its unused private reference while an existing pickup keeps its immutable snapshot. The directions endpoint recognises real snapshots by their geographic area or historical guidance marker. It can expose the frozen point to the assigned recipient during an active pickup. The app hides internal pin placeholder text.

Checkpoint 5 saves a verified organisation's new primary pin with `review_state=APPROVED` and advances both the organisation verification version and the primary review version. The organisation keeps its status and last administrator decision metadata. This transaction is allowed during active reservations because their destination is frozen. Initial verification and corrections for organisations awaiting an administrator decision retain their scoped review rules.

[Generated SQL](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/showcase-0009-to-0010.sql) · [Guarded development migration and acceptance](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_4.md)

# FoodBridge — database contract

MySQL with InnoDB, utf8mb4, SQLAlchemy and Alembic. Verify actual installed server version; use supported MySQL features and explicitly test constraint enforcement. All timestamps UTC (DATETIME(6), serialized with Z). IDs use UUID strings CHAR(36) initially; integer servings; money not modeled. Coordinates DECIMAL(9,6) with valid range. Enum-like values validated by schemas and DB constraints where supported. Index all FKs; use restrictive deletes for historical records, deactivate rather than delete. Do not store real personal data for demo.

## Tables (logical schema; add migrations by phase)
All tables include `id` UUID PK unless noted; mutable records include `created_at`, `updated_at`.

| Table | Fields and constraints |
|---|---|
| users | email_normalized UNIQUE, display_name, password_hash, role DONOR/RECIPIENT/COLLECTOR/ADMIN, is_active, created_at |
| organisations | name, type DONOR/RECIPIENT, verification_status PENDING/VERIFIED/REJECTED/SUSPENDED, verified_by FK users nullable, verified_at nullable |
| organisation_members | user_id FK users, organisation_id FK organisations, membership_role OWNER/MEMBER, UNIQUE(user_id,organisation_id); one active org per donor/recipient user in MVP enforced by service |
| locations | organisation_id FK, label, address_private, latitude, longitude; precise fields restricted |
| refresh_sessions | user_id FK, token_digest UNIQUE, expires_at, revoked_at, rotated_from nullable; no plaintext refresh tokens |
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
| audit_logs | actor_user_id nullable, action, entity_type, entity_id, sanitized_metadata JSON, created_at; append only |
| idempotency_keys | user_id FK, operation, key, request_digest, safe_result_reference, expires_at; UNIQUE(user_id,operation,key); never store OTP plaintext |
| simulation_runs (isolated) | seed, configuration JSON, generator_version, started_at, status |
| benchmark_results (isolated) | run_id FK, algorithm, algorithm_version, allocated_servings, demand_fulfilled, distance_proxy, runtime_ms, metadata JSON |

`locations` is created in P1.1. Phase 2 adds `donations.location_id` and `food_requests.location_id` foreign keys to the existing table. `food_requests` supports one open request per recipient/location in MVP. Enforce by locking recipient/location before checking/inserting; do not rely on a non-locking query. Only accept requests with positive integer demand and capacity, capacity <= demand (effective capacity may be lower). Categories and storage values are explicit controlled codes; empty/unknown values must not silently pass eligibility. Record allergen unknown explicitly.

## Relationships
```mermaid
erDiagram
 USERS ||--o{ ORGANISATION_MEMBERS : joins
 ORGANISATIONS ||--o{ ORGANISATION_MEMBERS : has
 ORGANISATIONS ||--o{ LOCATIONS : owns
 ORGANISATIONS ||--o{ DONATIONS : posts
 ORGANISATIONS ||--o{ FOOD_REQUESTS : requests
 DONATIONS ||--|| FOOD_SAFETY_RECORDS : declares
 DONATIONS ||--o{ ALLOCATIONS : supplies
 FOOD_REQUESTS ||--o{ ALLOCATIONS : receives
 ALLOCATIONS ||--o{ HANDOVER_OTPS : verifies
 ALLOCATIONS ||--o| COLLECTION_TASKS : assigned
 ALLOCATIONS ||--o{ STATUS_HISTORY : records
```

## Quantity invariants and locks
`donation_available = total_servings - reserved_servings - completed_servings`.
`request_available = min(requested_servings, capacity_servings) - reserved_servings - completed_servings`.
All counters nonnegative; sums cannot exceed total/effective capacity. Capacity applies to the entire request window; a new request is needed for a new capacity window. DB CHECK constraints where supported, plus service validation and tests. Reservation states: OFFERED, ACCEPTED, PICKUP_ASSIGNED, IN_TRANSIT, EXCEPTION. Terminal release: REJECTED, CANCELLED, EXPIRED before collection. COMPLETED moves reservation to completed exactly once. EXCEPTION retains reservation until explicit audited resolution; no automatic reuse.

Transaction pattern: lock affected donation rows sorted by ID, then request rows sorted by ID, then allocation rows sorted by ID, then task/OTP/rate/idempotency rows as applicable. Use consistent ordering across workflows; never call remote API while holding locks. Re-read state, time, eligibility, quantities and ownership; insert/update guarded rows, counters, status/audit/inbox atomically. Retry deadlocks only with bounded idempotent logic. Use idempotency key for offer creation and state transitions; same key+same digest returns safe prior result, different digest returns 409. OTP issue is intentionally non-replayable; retry requires controlled reissue and invalidates old code, rate counters persist. OTP verify can replay completion response without consuming again. Avoid committing incomplete transactions; persist failed attempt counters even on verification failure.

Acceptance locks and validates the unexpired `OFFERED` allocation, its existing reservation on both donation and request, ownership and current eligibility. Transition to `ACCEPTED` with reserved and completed counters unchanged. Unreserved supply, demand and capacity may each be zero because the allocation already holds its servings. The MySQL integration test in P3.4 must accept an offer reserving the donation's entire available balance and prove that retries leave one acceptance and unchanged counters.

Persist inbox rows from P4.6 together with the corresponding allocation state change. A rollback leaves no inbox row, and a retry uses the same event key for the same user and event. Read/unread updates are scoped by user and only affect `read_at`. Any Phase 6 Expo Push dispatch occurs after commit.

Recommended indexes: donations(lifecycle,collection_deadline), requests(lifecycle,availability_end), allocations(donation_id,state), allocations(request_id,state), allocations(state,offer_expires_at), notifications(user_id,read_at,created_at), status_history(allocation_id,created_at), refresh_sessions(user_id,expires_at), OTP(allocation_id,purpose,created_at). Measure before adding spatial indexing. Use composite constraints or service checks to ensure location belongs to resource org. No raw public DB access.

## Migration and data setup
P0.7 adds Alembic, DB credentials, readiness and a migration smoke test. Revision `0001` records the baseline in `alembic_version`. The existing `.env.example` names are `foodbridge_dev` for development and `foodbridge_test` for the isolated migration tests. The `foodbridge_app` runtime account has schema-scoped data privileges only. Run development migrations using `foodbridge_migrate` and use `foodbridge_test` for test migrations. See the [Windows MySQL setup](../README.md#configure-local-mysql-for-p07) for exact grants and commands.

Phase 1 adds identity, organizations, memberships, sessions, audit and idempotency, with `locations` created in P1.1. Phase 2 adds donations, requests and safety records, reusing `locations`. Phase 3 adds allocations and history. Phase 4 adds OTP, rate limits and the notifications table in P4.6. Phase 5 adds collections. Phase 6 adds device tokens for optional remote push. Phase 7 adds isolated simulation tables if persistence is needed. Never reset existing MySQL data. Test migrations against a dedicated empty database, then test rollback only on disposable fixtures. Seed scripts must explicitly check the demo or test target. Verify server version and connector support with an authenticated local connection.

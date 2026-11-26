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
| notifications | user_id FK, event_key, title, message, resource_type, resource_id, read_at nullable; UNIQUE(user_id,event_key) |
| device_tokens (later) | user_id FK, token protected, token_fingerprint UNIQUE, platform, enabled, last_seen_at |
| status_history | allocation_id FK, actor_user_id nullable for system, from_state, to_state, reason_code, created_at |
| audit_logs | actor_user_id nullable, action, entity_type, entity_id, sanitized_metadata JSON, created_at; append only |
| idempotency_keys | user_id FK, operation, key, request_digest, safe_result_reference, expires_at; UNIQUE(user_id,operation,key); never store OTP plaintext |
| simulation_runs (isolated) | seed, configuration JSON, generator_version, started_at, status |
| benchmark_results (isolated) | run_id FK, algorithm, algorithm_version, allocated_servings, demand_fulfilled, distance_proxy, runtime_ms, metadata JSON |

`food_requests` supports one open request per recipient/location in MVP. Enforce by locking recipient/location before checking/inserting; do not rely on a non-locking query. Only accept requests with positive integer demand and capacity, capacity <= demand (effective capacity may be lower). Categories and storage values are explicit controlled codes; empty/unknown values must not silently pass eligibility. Record allergen unknown explicitly.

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

Recommended indexes: donations(lifecycle,collection_deadline), requests(lifecycle,availability_end), allocations(donation_id,state), allocations(request_id,state), allocations(state,offer_expires_at), notifications(user_id,read_at,created_at), status_history(allocation_id,created_at), refresh_sessions(user_id,expires_at), OTP(allocation_id,purpose,created_at). Measure before adding spatial indexing. Use composite constraints or service checks to ensure location belongs to resource org. No raw public DB access.

## Migration and data setup
Phase 0: Alembic setup, connection and migration smoke; Phase 1: identity/org/session/audit/idempotency; Phase 2: locations/donation/request/safety; Phase 3: allocations/history; Phase 4: OTP/rate limits; Phase 5: collections; Phase 6: notifications/tokens (basic inbox may be added earlier); Phase 7: isolated simulation tables if persistence needed. Never reset existing MySQL data. Test migrations against a dedicated empty database, then test rollback only on disposable fixtures. Seed script must explicitly check demo/test target; no default admin credentials in source. Verify server version and connector support using actual commands at implementation.

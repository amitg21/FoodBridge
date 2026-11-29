# FoodBridge — REST API contract

Base `/api/v1`. JSON, snake_case fields, UUID strings, UTC ISO-8601 timestamps, integer servings. Use bearer access token on protected endpoints. All request/response models typed. List format `{ "items": [], "limit": 20, "offset": 0, "total": 0 }`; default 20, max 100, stable ordering. Scope lists to the authorized user, organization or assigned resource as applicable. Health and readiness responses expose no sensitive configuration. Liveness and readiness are implemented. The other endpoints below are planned.

## Error and retry conventions
```json
{"error":{"code":"ALLOCATION_CONFLICT","message":"The offer is no longer available.","details":[],"request_id":"example-request-id"}}
```
400 invalid operation, 401 missing/invalid token, 403 forbidden role/action, 404 unknown or non-visible resource, 409 conflict/state/quantity/idempotency, 422 invalid inputs, 429 rate limited, 503 dependency unavailable. Normalize framework validation errors. Mutation retries use `Idempotency-Key` header on listed transaction actions; do not repeat external notifications. Error messages must not leak resource existence across organizations. OTP failures generic, attempt counts tracked server-side.

## Endpoints
| Method and path | Role / behavior |
|---|---|
| GET /health | P0.6 public liveness. Returns HTTP 200 and `{"status":"ok"}` while the API is running, independent of DB connectivity and DB, JWT or OTP credentials. |
| GET /ready | P0.7 public readiness. Runs `SELECT 1` through the configured MySQL connection pool. Returns HTTP 200 with `{"status":"ok"}` on success. Missing or invalid DB settings and connection failures return HTTP 503 with `DEPENDENCY_UNAVAILABLE`, an empty `details` array and an opaque request ID. Optional integrations do not affect readiness. |
| POST /auth/register | public; donor/recipient only, pending verification |
| POST /auth/login | public; access + refresh token |
| POST /auth/refresh | refresh token rotation |
| POST /auth/logout | revoke refresh session |
| GET/PATCH /users/me | authenticated; own profile only, no role edits |
| POST /organisations | donor/recipient; own org, pending |
| GET/PATCH /organisations/{id} | own membership/admin, no self-verification |
| POST /organisations/{id}/verify | admin; approve/reject/suspend with reason |
| POST /locations | verified own org or onboarding as needed |
| GET/PATCH /locations/{id} | own organisation or specifically authorized admin; participants see precise pickup only via the relevant allocation detail after acceptance or assignment |
| POST /donations | verified donor; create listing and safety record |
| GET /donations | donor own/admin; recipient obtains offers instead of browsing private locations |
| GET/PATCH /donations/{id} | owner/admin read; owner edit before reservation |
| POST /donations/{id}/cancel | donor owner; cancel eligible uncollected portions only; conflict for picked-up portions unless exception workflow |
| POST /requests | verified recipient; one active per org/location |
| GET /requests | recipient own/admin |
| GET/PATCH /requests/{id} | owner/admin read; owner edit if no active reservations |
| POST /requests/{id}/cancel | owner; release eligible reservations and rematch |
| POST /matching/run | admin or owner donor for own donation; trigger bounded job, recheck transactions |
| GET /allocations | donor/recipient own, collector assigned, admin; state filter |
| GET /allocations/{id} | scoped detail; precise pickup visible only after acceptance/assignment |
| POST /allocations/{id}/accept | authorized recipient. Validates the existing reservation and current eligibility under lock, then transitions `OFFERED` to `ACCEPTED` without changing quantity counters. |
| POST /allocations/{id}/reject | recipient; OFFERED -> REJECTED |
| POST /allocations/{id}/cancel | authorized donor/recipient; pre-pickup release |
| POST /allocations/{id}/otp/generate | designated issuer; purpose DIRECT/PICKUP/DELIVERY; limited reissue |
| POST /allocations/{id}/otp/verify | designated different verifier; atomic state transition |
| POST /collections/tasks | admin; assign verified adult collector to accepted allocation |
| GET /collections/tasks | assigned collector/admin |
| GET /collections/tasks/{id} | assigned collector/admin; authorized participants read relevant status |
| POST /collections/tasks/{id}/accept | assigned collector; accept task |
| POST /collections/tasks/{id}/exception | participant/admin; report problem, retain reservation post-pickup |
| GET /collections/tasks/{id}/route | assigned collector/admin; approximate vs road estimate indicated |
| GET /notifications | P4.6 authenticated user's own paginated inbox, newest first by `created_at` and then `id`, both descending. |
| POST /notifications/{id}/read | P4.6 owner only. Set `read_at` on first transition to read and return the updated notification with 200. Repeat requests preserve the existing timestamp. |
| POST /notifications/{id}/unread | P4.6 owner only. Clear `read_at` and return the updated notification with 200. Repeat requests leave it unread. |
| POST /devices | Phase 6 optional Expo Push. Authenticated user registers their own push token. |
| DELETE /devices/{id} | Phase 6 owner revokes their push token. |
| GET /analytics/impact | role-scoped confirmed counts |
| POST /simulations | admin; bounded synthetic configuration only |
| GET /simulations/{id}/results | admin; explicitly synthetic results |

Use 201 for creation, 200 for reads/actions with result, 204 where no body. Matching may return 200 synchronous in MVP; use 202+job ID only if background jobs actually implemented. State changes, creates that reserve resources, cancellation and verification use idempotency keys. OTP generation returns plaintext once to authorized issuer only, never persists response in idempotency cache.

## Representative contracts
POST `/donations` (fictional data, valid times generated relative to demo clock; here illustrative only):
```json
{"food_name":"Rice and dal","category":"COOKED_VEG","total_servings":150,"location_id":"<uuid>","preparation_at":"2026-11-26T08:00:00Z","collection_deadline":"2026-11-26T09:00:00Z","safety":{"storage_requirement":"HOT_CONTROLLED","handling_declaration":"Synthetic demo only","allergen_codes":[],"allergens_known":true,"attested":true}}
```
Response: `id`, submitted public fields, `donor_org_id`, `lifecycle`, `reserved_servings`, `completed_servings`, `available_servings`, timestamps. Actual collection deadline chosen by authorized donor per approved procedures, never automatically certified by app.

POST `/requests` fields: `location_id`, `requested_servings`, `capacity_servings`, `urgency`, `accepted_categories`, `supported_storage`, `excluded_allergens`, `availability_start`, `availability_end`, `max_distance_km`. Response adds id, recipient_org_id, lifecycle and balance fields.

Allocation response fields: `id`, `donation_id`, `request_id`, `allocated_servings`, `state`, `score`, `score_breakdown`, `algorithm_version`, `offer_expires_at`, `distance_kind` (STRAIGHT_LINE or ROAD), `distance_km` nullable, `created_at`, `completed_at` nullable. Before acceptance no precise pickup address/coordinates. Do not return OTP digest or private safety/admin notes.

Acceptance requires the authorized recipient, an unexpired offer, current eligibility and the offer's existing reservation on both resources. A fully reserved donation can show `available_servings: 0` and still accept the offer. A state, eligibility or reservation conflict returns 409. Idempotent retries do not reserve or count servings again.

Notification responses include `id`, `title`, `message`, `resource_type`, `resource_id`, `created_at` and nullable `read_at`. A null `read_at` means unread. Offers notify the recipient side, acceptance notifies the donor side, and cancellation, expiry and completion notify both sides. Create rows only for active users on the relevant side who are authorized to view the allocation. Rows are visible after the allocation transaction commits. Read/unread updates to missing or other users' notifications return 404. Inbox and push payloads omit OTPs and precise pickup details. The inbox works without Expo Push or any external notification service.

OTP generation body: `{"purpose":"DIRECT"}`. Response: `{"code":"012345","expires_at":"<UTC>","purpose":"DIRECT"}` example only. Verify body: `{"purpose":"DIRECT","code":"012345"}`. Code is string (leading zeros preserved). Success response includes allocation state and completion timestamp (or IN_TRANSIT for pickup). Never put OTP in logs, notifications or query parameters. Direct: donor issues, recipient verifies. Collector: donor issues PICKUP, collector verifies; recipient issues DELIVERY, collector verifies. OTP confirms handover, not safety.

Analytics response: `completed_servings`, `completed_allocations`, `allocated_servings` (current reserved + completed), `scope`, `data_mode` DEMO/LIVE, period filters and denominator fields for rates. Never count offered portions as completed. Simulation: seed, donor_count, recipient_count, donation_count, algorithm list; validate bounds (initial cap 100 donors/recipients, 1000 donations; cap runtime and graph size separately). Result includes actual measured runtimes, allocated totals, proxy distances, seed, generator and algorithm versions. No live table updates.

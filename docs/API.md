# FoodBridge — REST API contract

Base `/api/v1`. Use JSON, snake_case fields, UUIDs and UTC ISO-8601 timestamps. Use bearer access tokens on protected endpoints. All request and response models are typed. Lists use `{ "items": [], "limit": 20, "offset": 0, "total": 0 }` with a default of 20, a maximum of 100 and stable ordering. Scope lists to the authorised user, organisation or assigned resource.

The active showcase uses authentication, recipient verification, one saved location per organisation, whole donations, scoped discovery and direct reservations. Donors can post after confirming their location without administrator approval. Earlier declared donations remain readable in donor history. Quantity-based creation, recipient requests and saved-location management are archived contracts. Planned request-driven endpoints belong to the superseded design. [Active roadmap](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/ROADMAP.md#active-roadmap--direct-pickup-showcase)

The hosted configuration serves the active API contract through the configured HTTPS hostname once deployed. Donor and recipient registration are supported, with shared hosted auth quotas and the same recipient approval policy. Local fixture catalog routes and archived write contracts remain outside hosted access. Hosted readiness also checks database identity, schema revision and the distinct OTP secret. D4 runs this probe privately before enabling public traffic. [Railway runbook](RAILWAY_DEPLOYMENT.md)

Checkpoint 3 accepted reservation-based OTP handover and the donor Donations and History views on 2026-12-11. Checkpoint 4 accepted geographically scoped discovery for both roles on 2026-12-12. The allocation OTP, matching, collector and inbox examples below describe historical plans. [Approved requirements matrix](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

## Checkpoint 5 Home summary

`GET /api/v1/users/me/home` returns an organisation-scoped snapshot for the local showcase. The route uses bearer authentication, the loopback demo gate and `Cache-Control: no-store`. It accepts no role or organisation selector. The active account and current matching membership determine the scope. Owners and members can read their own totals and activity in any verification state. The existing role, ownership and verification checks govern discovery, precise pickup data and writes.

```json
{
  "role": "DONOR",
  "confirmed_pickups": 1,
  "activity": { "active_pickups": 1, "active_listings": 1 },
  "server_time": "2035-01-01T12:00:00Z"
}
```

`RECIPIENT` responses omit `activity.active_listings`. Confirmed pickups count distinct committed `COMPLETED` reservation IDs, including historical pickups. Donors are scoped by ownership of the donation. Recipients are scoped by reservation membership. Current activity uses the server deadline and includes active, unelapsed holds. An active donor listing is a future, open whole donation or an older listing with an outstanding pickup. Elapsed holds are excluded without an expiry sweep.

The response can include `active_pickup` (the earliest unelapsed hold by deadline) and `recent_handovers` (up to two most recent committed completions). These fields use the scoped reservation summary shape. Home omits pickup addresses, coordinates, contact fields and OTPs.

`401 INVALID_CREDENTIALS` applies when authentication fails. `403 FORBIDDEN` applies to unsupported roles and accounts without matching membership. The client continues to use `GET /users/me/organisation` for onboarding. `404 NOT_FOUND` applies when local demo access is unavailable. Database errors use `503 DEPENDENCY_UNAVAILABLE`. Retrying the read is safe. [Checkpoint 5 verification](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_5.md)

## Organisation contact and pickup phone sharing

`GET /api/v1/organisations/{id}/contact` returns nullable `name`, `phone`, `email`, the boolean `share_phone` and the saved `primary_location_label` when available. Only current members of that organisation can read it. The owner saves the four editable fields together using `PATCH` on the same route. A phone is optional and uses international `+` format with 8–15 digits. Sharing is off by default and requires a phone. Contact email is independent of the sign-in email. Private reads and writes use `Cache-Control: no-store`.

`GET /api/v1/reservations/{id}` and `GET /api/v1/donations/{id}/reservations/{pickup_id}` can include `pickup_phone` from the other organisation. The field is present only when that organisation opts in and both participants retain access to the active, unelapsed pickup. The app refreshes this detail before opening the dialer. Contact names and emails stay within the owning organisation. Discovery, summaries and terminal pickup history omit private contact fields.

Donor donation lists can combine the existing `view` and pagination with `status` (`AVAILABLE`, `RESERVED`, `COMPLETED`, `CANCELLED`, `EXPIRED` or `ARCHIVED`). The server applies the filter before counting and paging.

## Checkpoint 4 geography

The showcase uses the loopback demo configuration. The current app uses real-pin nearby discovery. Donors can find recipients after confirming their own location, and recipients need approval to browse donations. Both feeds apply the radius on the server before paging. `mode=nearby` defaults to 10 km and accepts 5, 10, 25 and 50 km. Older clients can use the synthetic city catalog and select a city centre or area origin. Their `mode=same_city` queries reject a radius.

| Method and path | Contract |
| --- | --- |
| `GET /geography/catalog` | Signed-in donor or recipient in the demo. Returns catalog version, synthetic cities, centres and coarse areas. |
| `GET /geography/catalog/{city_id}/areas/{area_id}/fixture-sites` | Returns approved synthetic points and fictional addresses for selection. The response has no ownership associations. |
| `GET /users/me/organisation` | Includes `location_review` with derived review state, current verification version and approved coarse primary context when present. |
| `GET /organisations/{id}/primary-location` | Current organisation members can preview their saved location. Returns its ID, label, coarse publication preference and exact pin when mapped, or `null` when no location is saved. The response uses `Cache-Control: no-store`. |
| `GET /organisations/{id}/verification-submission` | Scoped organisation member or admin. Returns review state and the submitted coarse area, including before approval. |
| `POST /organisations/{id}/verification-submissions` | Owner, one `Idempotency-Key`, current `expected_verification_version`, a `fixture` and exactly one of `location_id` or `label`. This route also saves the current location. Donors can use a confirmed real pin immediately. `publish_coarse_area` is a recipient opt-in. Approved recipients keep their status when saving a new pin. For profiles awaiting an administrator decision, a material change with active pickups returns `409 PRIMARY_LOCATION_ACTIVE_PICKUPS`. Exact replays return the original safe receipt and replay header. |
| `POST /organisations/{id}/verify` | Approval of a recipient checks the submitted owned location and version. Missing submission returns `409 VERIFICATION_SUBMISSION_REQUIRED`. See the versioned decision and donor moderation rules below. |
| `GET /discovery/recipient-organisations` and `/{id}` | Active donor profile. Returns verified recipients with an approved primary and an opted-in qualifying area. The server ranks qualifying places by distance, area ID and location ID and returns one row per organisation. Nearby sorts by distance and organisation ID. Same city sorts by display name and organisation ID. |
| `GET /donations/discovery` and `/{id}` | Verified recipient. Applies geographic scope and lists only open, unexpired, unreserved whole donations. Optional `category` must match every item. Nearby sorts by distance, deadline and ID. The assigned organisation can read a reserved listing's scoped discovery detail. |
| `GET /reservations/{id}/directions` | Assigned recipient with an active unexpired pickup on an open listing and an eligible donor and verified recipient. Returns the immutable destination for a real map pin or an eligible historical location. Pickups without a routable snapshot can retain a saved address. The response uses `Cache-Control: no-store`. |

Map and list show the same loaded rows. Discovery projects city, area, marker anchors and distance bands. Private addresses, exact coordinates, saved location IDs and route destinations stay out of discovery. Existing reservation, history and OTP APIs retain their scope and lifecycle rules. The archived location contract below records the earlier saved-location workflow.

### Search and movable pickup pins

`GET /geography/place-search?query=...` is a local demo endpoint for signed-in donor and recipient accounts. It accepts a city or area name and returns up to six public place labels and points from Photon (OpenStreetMap data). FoodBridge submits searches on request with a process-wide limit of one request per second. Search availability is independent of the demo catalog and map picker.

The app centres the map on the first match and lets the user select another result marker or move the pin directly. Both discovery screens show the list below the map and retain the list when map tiles are unavailable.

The location editor's verification submission accepts `{ "source": "real", "latitude": 23.256123, "longitude": 77.412345 }` in `fixture`. Coordinates allow up to six decimal places. Older `city_id` and `area_id` pin inputs and named `site_id` inputs remain supported for compatibility. The local access gate applies to pin writes. For an active pickup, the authorised directions route returns the frozen real pin as `destination` for navigation and retains `private_pin` for compatibility.

The current app queries `city_id=real&mode=nearby&origin=auto` on both discovery feeds and their detail routes. The server resolves the caller’s approved real primary pin and applies the requested radius using approximate grid centres of 0.02 degrees. Donor discovery considers verified recipient organisations that opted in to publish the coarse area of their approved primary pin. Recipient Browse considers eligible nearby donations at their real pickup pins, using the immutable snapshot once booked. Map markers, distance bands and nearby eligibility share the same coarse points. The owning organisation’s approved review can include its coarse `primary.marker` for map centring. Previously saved locations referenced by donations and reservations remain in history. Legacy discovery requests continue to use the original city and area rules.

## Checkpoint 3 direct handover

The same loopback demo gate, bearer authentication and no-store policy apply. The recipient must remain verified. Eligible donor owners can issue codes without approval. Moving a saved pin without an authorisation change preserves a current code and its original expiry. OTP endpoints require current `OWNER` membership on the designated side. An unrelated reservation returns `404 NOT_FOUND` and an incorrect role or membership returns `403 FORBIDDEN`.

| Method and path | Contract |
| --- | --- |
| `GET /donations/{id}/reservations/{pickup_id}` | Owning donor owner or member. Returns the existing reservation summary with recipient display name and no precise pickup fields. |
| `GET /reservations/{pickup_id}/otp` | Either eligible participating owner. Returns `{id,state,issuance_id,issued_at,expires_at,issue_limit_until,attempt_limit_until,server_time}`. The state is `NOT_ISSUED`, `CURRENT`, `EXPIRED` or `INVALIDATED`. Issuance metadata is nullable before the first issue. Limit timestamps are nullable when open. |
| `POST /reservations/{pickup_id}/otp/issue` | Donor owner. Send `{expected_issuance_id}` from status, using null before the first issue. Returns `200 {id,issuance_id,issued_at,expires_at,code}`. The fresh response includes the six-digit string. An authorised keyed replay returns the original metadata and null for `code`. Refresh status before displaying a fresh issue or recovering an interrupted issue. |
| `POST /reservations/{pickup_id}/otp/verify` | Recipient owner. Send `{issuance_id,code}` with six ASCII digits as a string. Returns `200 {id,lifecycle:"COMPLETED",completed_at}`. An exact authorised replay returns the original receipt, including after the pickup deadline while the receipt is live. |

Both POSTs use one existing-format `Idempotency-Key`, scoped to actor and operation for 24 hours. Successful receipt responses include `Idempotency-Replayed`. An exact replay of a saved mismatch returns `422 OTP_INVALID` without a new charge. A changed payload using the same live key returns `409 IDEMPOTENCY_CONFLICT`. Fresh actions at or beyond the reservation deadline return `409 RESERVATION_STATE_CONFLICT`. Expired current codes return `409 OTP_EXPIRED` while the pickup is still active. A missing, superseded or version-invalidated issuance, or an obsolete issuance expectation, returns `409 OTP_STALE`. An in-scope unverified organisation returns `409 ORGANISATION_STATE_CONFLICT`. A locked budget returns `429 OTP_ATTEMPT_LIMIT` or `429 OTP_ISSUE_LIMIT` with `Retry-After`. Bad shape returns `422 INVALID_INPUT`. Missing key configuration and database failures return `503 DEPENDENCY_UNAVAILABLE`.

The donor client can redisplay a code already held in account-isolated process memory by calling the authorised status endpoint after navigation, foregrounding, returning to the original donor account or recovering connectivity. Display requires the same current issuance and original unexpired expiry. Status returns metadata only and consumes no issuance allowance. [Final retention acceptance](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_3.md#final-otp-retention-android-acceptance)

Both histories include `COMPLETED` rows with `ended_at` equal to the completion time. Recipient detail clears the pickup place after completion. OTP consumption closes a whole donation and marks its reservation completed atomically. The donation then appears in the donor's History with its original items. Already-booked historical split pickups retain their original completion accounting.

## Whole donations and direct reservations

`POST /donations` takes `{ "items": [{ "name": "Rice", "category": "COOKED_VEG" }, { "name": "Bread" }], "location_id": "<primary-location UUID>", "collection_deadline": "2035-01-01T14:00:00Z" }`. Item names are trimmed and limited to 160 characters. The list accepts 1-10 items in order. Category is optional. An eligible donor owner provides an idempotency key and the ID of the currently confirmed real primary location. A missing, changed or different primary location returns `409 PRIMARY_PICKUP_LOCATION_REQUIRED` for a fresh post. `photo_base64` optionally carries one JPEG, limited to 384 KiB and 1280 pixels per edge. The server re-encodes the image to remove metadata. Photo bytes are returned in the owner's detail and eligible recipient Browse detail only. `PATCH /donations/{id}` accepts the item list, deadline and optional photo replacement until the first reservation. An eligible owner may remove the photo with a photo-only patch using `{ "photo_base64": null }`, including after a booking. The donation keeps its pickup location from publication onward. Moving or renaming a published location creates a new version of the location for future donations. Exact idempotent creation replays return the original receipt after a primary location change. Donor list and detail return `items`, `status` and `legacy_listing` for synthetic donations. The status is `AVAILABLE`, `RESERVED`, `COMPLETED`, `CANCELLED`, `EXPIRED` or `ARCHIVED`. Legacy declared-donation list and detail payloads keep their original fields.

Reservation routes require loopback demo mode. All reads return `Cache-Control: no-store`. List reads support `view=active` by default or `view=history` and sort by creation time and ID, newest first. History includes cancelled, expired and completed reservations. `expires_at` is exclusive. At that time a pickup reads as expired even before housekeeping persists the transition.

| Method and path | Behaviour |
| --- | --- |
| `POST /reservations` | A verified recipient owner sends `{ "donation_id": "<uuid>", "radius_km": 10 }` to reserve every item. The permitted radius is 5, 10, 25 or 50 km. An omitted radius defaults to 50 km for older clients. Fresh bookings check the saved origin and the same real-pin scope as Browse. Requires `Idempotency-Key`. Returns `201`, `Location: /api/v1/reservations/{id}` and the safe receipt. An active whole donation has one assigned organisation. |
| `GET /reservations` | Recipient owners and members list their own pickups. Each row includes the donation ID, food items, donor display name, status, creation time, pickup deadline and end time. `legacy_pickup` marks an existing split reservation. |
| `GET /reservations/{id}` | Same recipient scope. Returns `pickup` with the frozen label and fictional address only while the reservation is active, the deadline is in the future, the donation is open and the donor is eligible and the recipient is verified. Otherwise `pickup` is null. |
| `POST /reservations/{id}/cancel` | Verified recipient owner cancels an active, unelapsed pickup with `{}` and `Idempotency-Key`. A donor suspension leaves cancellation available to a verified recipient. Returns `200` with `id`, `lifecycle: CANCELLED`, and `cancelled_at`. |
| `GET /donations/{id}/reservations` | Donor owners and members list reservations only for their own synthetic donation. The organisation display name is the recipient's. |

Pickup and reservation lists omit precise pickup fields. Browse detail may return `has_active_reservation: true` for the caller's organisation. Synthetic donation editing freezes after the first booking. An eligible donor owner can cancel an open, unexpired whole donation while there is no active reservation. A recipient cancellation releases the whole donation for another booking before its deadline. Older synthetic listings remain readable for participants and are excluded from new discovery and reservation creation.

`401` applies to invalid authentication, `403` to forbidden roles, and `404` to inaccessible resources or historical listings on the new reserve path. `409 RESERVATION_STATE_CONFLICT` covers stale lifecycle, deadline or location. `409 DONATION_ALREADY_RESERVED` covers an existing hold. A recipient organisation that loses verification can still read its scoped history and pickup status. Its reservation mutations return `409 ORGANISATION_STATE_CONFLICT`. Expiry ignores verification status.

Reserve and cancel return `Idempotency-Replayed` on successful keyed responses. The same authorised actor, operation, key and payload receives the original receipt during the replay period. Creation receipts remain eligible through the pickup deadline plus 24 hours, subject to the maximum stored timestamp. Cancellation uses the standard 24-hour replay window. Altered payloads return `409 IDEMPOTENCY_CONFLICT`. The original creation receipt can replay after cancellation or expiry, so use current pickup detail for lifecycle and access. Receipts contain no private pickup details. [Accepted Checkpoint 2 evidence](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_2.md)

## Error and retry conventions
```json
{"error":{"code":"ALLOCATION_CONFLICT","message":"The offer is no longer available.","details":[],"request_id":"example-request-id"}}
```
400 invalid operation, 401 missing/invalid token, 403 forbidden role/action, 404 unknown or non-visible resource, 409 conflict/state/quantity/idempotency, 422 invalid inputs, 429 rate limited, 503 dependency unavailable. Normalize framework validation errors. Mutation retries use `Idempotency-Key` header on listed transaction actions; do not repeat external notifications. Error messages must not leak resource existence across organizations. OTP failures generic, attempt counts tracked server-side.

## Endpoints

This inventory includes historical contracts from earlier checkpoints. The active whole-donation, reservation, geography and recipient review contracts take precedence.
| Method and path | Role / behavior |
|---|---|
| GET /health | P0.6 public liveness. Returns HTTP 200 and `{"status":"ok"}` while the API is running, independent of DB connectivity and DB, JWT or OTP credentials. |
| GET /ready | Public. Requires a successful MySQL `SELECT 1` and valid auth configuration. Returns 200 with `{"status":"ok"}` or 503 with `DEPENDENCY_UNAVAILABLE`. The message indicates whether the database or authentication is unavailable. |
| POST /auth/register | Public. Creates a DONOR or RECIPIENT account and returns 201 with the account fields. Organisation onboarding and verification happen separately. |
| POST /auth/login | Public. Returns 200 with an access and refresh token pair. |
| POST /auth/refresh | Public with the refresh token in the body. Returns 200 with a new token pair. |
| POST /auth/logout | Bearer access token and refresh token in the body. Revokes the caller's corresponding refresh family. Returns 204 for a valid caller with a well-formed token, including already revoked, unknown or unowned tokens. |
| GET /users/me | Bearer access token. Returns 200 with the caller's account fields. |
| GET /users/me/organisation | Bearer access token. Returns 200 with the caller's matching organisation and membership role, or JSON `null` when absent. |
| PATCH /users/me | Planned own-profile editing. Role and verification remain server managed. |
| POST /organisations | Active donor or recipient with no membership. Creates a PENDING organisation of the matching type and an OWNER membership. Returns 201. |
| GET /organisations/{id} | Matching organisation member or active admin. Returns the organisation profile. |
| PATCH /organisations/{id} | Active owner of the matching organisation. Updates the organisation name. |
| POST /organisations/{id}/verify | Active admin. Requires a verification decision and an `Idempotency-Key` header. |
| POST /locations | Active owner of a matching PENDING or VERIFIED organisation. Returns 201. |
| GET /locations | Active donor or recipient OWNER or MEMBER lists their own organisation's location IDs and labels. |
| GET /locations/{id} | Active member of the matching organisation. Returns the private location fields. |
| PATCH /locations/{id} | Active owner of a matching PENDING or VERIFIED organisation. Updates supplied location fields. |
| POST /donations | Verified donor OWNER creates a listing and donor declaration. Requires an idempotency key. |
| GET /donations | Matching donor OWNER or MEMBER reads their organisation's listings. Active administrators can read across organisations. |
| GET /donations/{id} | Matching donor OWNER or MEMBER reads own detail. Active administrators receive restricted detail. |
| PATCH /donations/{id} | Verified donor OWNER edits an open, unelapsed donation with zero reserved and completed servings. |
| POST /donations/{id}/cancel | Verified donor OWNER cancels an open, unelapsed donation with zero reserved and completed servings. Requires an idempotency key. |
| POST /requests | Verified recipient OWNER, one OPEN request per organisation and location. Returns an immutable 201 receipt. Requires an idempotency key. |
| GET /requests | Recipient OWNER or MEMBER within their organisation, or active administrator using the restricted projection. |
| GET /requests/{id} | Same scope and projection as the list. |
| PATCH /requests/{id} | Verified recipient OWNER, unelapsed OPEN request and zero reserved and completed servings. |
| POST /requests/{id}/cancel | Same write guards as PATCH. Returns an immutable 200 receipt and frees the OPEN slot. Requires an idempotency key. Reservation release and rematching belong to Phase 3. |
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

## Authentication

| Request or response | Fields |
|---|---|
| Register request | `email`, `password`, `display_name`, `role` (`DONOR` or `RECIPIENT`) |
| Login request | `email`, `password` |
| Refresh and logout requests | `refresh_token` |
| Account response | `id`, `email`, `display_name`, `role` |
| Token-pair response | `access_token`, `refresh_token`, `token_type` (`bearer`), `expires_in` in seconds |

Use `Authorization: Bearer <access_token>` for protected requests. Send credentials and refresh tokens only in JSON bodies. Auth responses use `Cache-Control: no-store`. The accepted email format is an ASCII dot-atom local part and a dot-separated domain. The server trims and lowercases the address and preserves dots and plus suffixes. Display names are trimmed and have 1–120 characters. Donor and recipient registration and local administrator provisioning require 8–128 password characters, with control characters rejected and whitespace preserved. Auth POST bodies are limited to 8 KiB and reject unexpected fields.

Access JWTs last up to 15 minutes. A login begins a refresh family with a fixed lifetime of up to seven days. A refresh replaces the previous token and preserves the deadline. Reuse of a rotated token revokes the active descendant in that family. Keep one refresh request in flight per family. If two requests use the same token, one can return a new pair before the other revokes its refresh token. The client must sign in again after a rejected refresh. Access tokens issued by the current server are bound to the current refresh session. Rotation, replay revocation and logout also invalidate access for revoked sessions. Logout accepts an expired signed access token to authenticate the account for revocation only. Access tokens issued before the change expire on their original schedule.

Missing or invalid authentication returns a generic 401 `INVALID_CREDENTIALS` with a Bearer challenge. Duplicate registration returns 409 `EMAIL_CONFLICT`, which can reveal whether an address is registered. Invalid request bodies return 422 `INVALID_INPUT`, oversized bodies return 413 `REQUEST_TOO_LARGE`, and throttled requests return 429 `RATE_LIMITED` with `Retry-After`. Missing auth configuration or a database failure on an auth route returns 503 `DEPENDENCY_UNAVAILABLE`. Error bodies omit submitted credentials and tokens.

## Organisation onboarding and verification

`GET /organisations/verification-queue` requires an active administrator. It lists recipient reviews with a matching current version and valid mapped location, including corrections from suspended recipients. Each entry exposes the organisation ID, name, `type: RECIPIENT`, review time and version, verification status, and coarse area. Exact coordinates and private addresses are excluded. Use `limit` (default 20, maximum 100) and `offset` (default 0, maximum 10000). The response returns `items` and nullable `next_offset`. Results are ordered by newest submission and then organisation ID.

Administrators can approve or decline a recipient queue item in the app. It sends the item's status and version with a reason and an `Idempotency-Key` to `/organisations/{id}/verify`. The backend revalidates the submitted location and version under the organisation lock and writes the audit and idempotency records. Donor profiles share the status columns for compatibility and moderation. The API returns `403` for donor declines and for approval attempts on active donors. Administrators can suspend an eligible donor or restore a restricted donor using the existing `APPROVE` action and a valid saved location record. Restoration returns the donor to internal `PENDING`, eligible to post with a confirmed real pin. Exact previously recorded decision replays retain their original receipt. The `verified_by` and `verified_at` values in a decision receipt identify the administrator and decision time, including for moderation.

| Request or response | Fields |
|---|---|
| Create organisation | `name` (1–160 characters), `type` (`DONOR` or `RECIPIENT`) |
| Update organisation | `name` |
| Organisation profile | `id`, `name`, `type`, `verification_status`, `verification_version`, nullable `verified_at` |
| Own organisation lookup | `organisation` (organisation profile) and `membership_role` (`OWNER` or `MEMBER`), or JSON `null` |
| Verification request | `action` (`APPROVE`, `REJECT`, `SUSPEND`), `expected_status`, `expected_version` (integer), `reason` |
| Verification result | `id` (organisation), `verification_status`, `verification_version`, `verified_by`, `verified_at` |
| Create location | `organisation_id`, `label` (1–120 characters), `address_private` (1–255 characters), numeric `latitude`, numeric `longitude` |
| Update location | One or more non-null `label`, `address_private`, `latitude` or `longitude` values |
| Location result | `id`, `organisation_id`, `label`, `address_private`, numeric `latitude`, numeric `longitude` |

All these routes require bearer authentication and an active account. Organisation reads and writes check membership separately from the global account role. An OWNER can edit the profile, and a MEMBER can read it. An active ADMIN can read the profile for verification. Public inputs reject extra fields, including membership roles, verification fields, and location reassignment. Existing membership holds the one-organisation slot across all verification states. The API returns 401 for invalid authentication, 403 for disallowed actions within a visible scope, 404 for missing or out-of-scope resources, and 409 for duplicate onboarding or a conflicting decision. Malformed bodies and missing or malformed idempotency headers return 422.

| Recipient's expected current state | Action | Result |
|---|---|---|
| PENDING | APPROVE | VERIFIED |
| PENDING | REJECT | REJECTED |
| VERIFIED | SUSPEND | SUSPENDED |
| REJECTED or SUSPENDED | APPROVE | VERIFIED |

For a new decision, read the organisation profile and submit its `verification_status` as `expected_status` and its `verification_version` as `expected_version`. Both must match the locked row. A stale snapshot or invalid transition returns `409 VERIFICATION_STATE_CONFLICT`. Missing or invalid versions for new decisions return 422. Versions are JSON integers from 0 to 4294967295. Existing and new organisations start at 0 when revision `0004` is applied or when they are created. Each successful transition increments the version once. Profile edits, rejected decisions, rolled-back transactions and exact idempotent replays leave it unchanged. A newer version can reject a stale decision even when the current status matches its expected status. `reason` is one of `REVIEW_COMPLETED`, `ELIGIBILITY_CONFIRMED`, `INCOMPLETE_INFORMATION`, or `POLICY_CONCERN`. The service records the latest decision actor and UTC time and audits the state change. Reason codes keep free-text personal details out of the audit.

Use a new `Idempotency-Key` of 1–128 ASCII letters, digits, periods, underscores, tildes, or hyphens for each intentional verification. The key is scoped to the active administrator and verification operation. For 24 hours, a retry with the same organisation, action, expected status, expected version, and reason returns the original 200 result, including its original version, even after subsequent decisions. An exact retry of an unexpired pre-`0004` request must still omit `expected_version` and returns its stored result with version 0. These compatibility retries leave the audit history and current version untouched. Changing any of those fields with the same unexpired key returns 409. Failed operations do not consume the key. After expiry, the key can be used for a new decision subject to the usual state checks.

Location coordinates allow up to six decimal places, with latitude between −90 and 90 and longitude between −180 and 180. Global ADMIN status alone gives no private location access. Allocation-based disclosure and any location-specific administrative grant belong to later phases.

## Owned location discovery

The following location management endpoints are archived.

`GET /locations` returns `{"items":[{"id":"<uuid>","label":"Synthetic site"}],"limit":20,"offset":0,"total":1}`. The organisation comes from current donor or recipient membership. Owners and members can list their own locations in any verification state. A donor or recipient without matching membership receives an empty page. Administrators and collectors receive `403 FORBIDDEN`. Missing or invalid bearer authentication and disabled accounts receive `401 INVALID_CREDENTIALS` with a Bearer challenge.

The list accepts `limit` from 1 to 100 (default 20) and `offset` from 0 to 10000 (default 0). Unknown, repeated and invalid query parameters return `422 INVALID_INPUT`. Results sort by `created_at DESC, id DESC`. The scoped total and page use one read snapshot. An empty page past the last location still reports the scoped total. Dependency errors return a sanitized `503 DEPENDENCY_UNAVAILABLE`. All responses use `Cache-Control: no-store`.

Each item contains only the ID and selection label. Existing membership rules govern access to private location detail. The collection supports rediscovery across sessions and devices. Labels may repeat, so use the location ID to identify a record. Location creation has no idempotency key contract. After an ambiguous creation, reconcile the scoped list before resubmitting. [Accepted synthetic verification](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/P2_4A_LOCATION_ACCEPTANCE.md#accepted-result-2026-12-06)

## Supply and demand input contracts

P2.1 supplies reusable input and audit validation. The donation routes verify location ownership in the write transaction and persist audit events with their corresponding mutations. Creation saves the donation and required donor declaration in a single transaction.

| Code set | Values |
|---|---|
| Food category | `COOKED_VEG`, `COOKED_NON_VEG`, `BAKED_GOODS`, `FRESH_PRODUCE`, `PACKAGED_FOOD` |
| Storage | `AMBIENT`, `HOT_CONTROLLED`, `CHILLED`, `FROZEN` |
| Allergen | `CELERY`, `CRUSTACEANS`, `EGG`, `FISH`, `GLUTEN_CEREALS`, `LUPIN`, `MILK`, `MOLLUSCS`, `MUSTARD`, `PEANUT`, `SESAME`, `SOY`, `SULPHITES`, `TREE_NUTS` |
| Lifecycle | `OPEN`, `CLOSED`, `EXPIRED`, `CANCELLED` |
| Urgency | `LOW`, `MEDIUM`, `HIGH` |

- Servings are JSON integers from 1 through 2147483647. Request capacity is at most demand. Numeric strings, booleans and fractional quantities are invalid. Food name and handling declaration are trimmed and limited to 160 and 500 characters respectively. Both are required and reject control characters.
- Provided dates require an ISO-8601 time and explicit offset, with at most six fractional digits. Numeric epochs and timezone-naive values are invalid. Normalize dates to UTC and serialize them with `Z`. Donation publication and edits require a future pickup deadline. Known preparation must strictly precede the deadline and be at or before the current server clock. Requests require availability start to strictly precede availability end, and creation and edits require a future end.
- Distance is a positive finite JSON number with at most three decimal places and a storage maximum of 99999.999 km. Recipient request create and PATCH parse bounded JSON with decimal tokens preserved before validation. Malformed JSON and validation errors return sanitized `422` responses. Any operational distance policy is independent of storage.
- Arrays use exact codes and reject duplicates, invalid types, nulls, and omissions. Recipients select at least one category and storage capability. An explicit empty `excluded_allergens` means the recipient declared no exclusions. For a donor, `allergens_known: true` and an empty array means the donor declared none of the supported codes. `false` requires an empty array and records unknown compatibility. Future eligibility rejects unknown or missing compatibility data. These declarations carry no guarantee about actual allergens or food safety.
- Creation input requires `attested: true` for a donor declaration. The donation service derives the organisation from the authenticated scope and records the attestation timestamp from the server clock. Server-managed IDs, lifecycle, counters, generated columns and timestamps are outside the creation payload. The specified location ID and preparation, deadline or availability dates are input fields. Services verify location ownership in the write transaction and preserve the existing private location rules.

### Supply and demand audit events

All events use the existing `audit_logs` table. Set `entity_type` to `donation` or `food_request`, use the resource ID as `entity_id`, and include `organisation_id` in allowlisted metadata. Owner actions have an authenticated actor and system expiry has a null actor.

| Donation action | Request action | Additional metadata |
|---|---|---|
| `DONATION_CREATED` | `FOOD_REQUEST_CREATED` | `to_lifecycle=OPEN` |
| `DONATION_UPDATED` | `FOOD_REQUEST_UPDATED` | `changed_fields`, a sorted list of approved field names with no values |
| `DONATION_CANCELLED` | `FOOD_REQUEST_CANCELLED` | `from_lifecycle=OPEN`, `to_lifecycle=CANCELLED`, `reason_code=OWNER_CANCELLED` |
| `DONATION_EXPIRED` | `FOOD_REQUEST_EXPIRED` | `from_lifecycle=OPEN`, `to_lifecycle=EXPIRED`, and `COLLECTION_DEADLINE_ELAPSED` or `AVAILABILITY_ENDED` as the respective reason code |

Keep submitted values, free-text declarations, private location data, credentials, tokens and digests out of metadata. P2.2, P2.3 and P2.5 write events in the business transaction for a successful change. No-op retries, rollbacks and idempotent replays leave no duplicate audit event. Once allocation history exists, donation edits require that the donation has never been reserved. Released reservations still count as previous reservations.

## Donation management

**Historical Checkpoint 1 showcase.** The original five-field synthetic form used a single food name and a serving count. Checkpoint 5 replaced that request and response shape with the [whole-donation contract](#whole-donations-and-direct-reservations). The declared donation create route still requires a declaration.

Verified recipient members can use `GET /donations/discovery` with optional `category`, `limit` (1–100) and `offset` (0–10000), and `GET /donations/discovery/{id}`. Results contain only `id`, `food_name`, `category`, `donor_display_name`, `available_servings` and `collection_deadline`. The display name is the donor organisation name. The feed requires a verified donor, owned pickup location, future deadline, positive availability and an open synthetic listing. Pages sort by deadline then ID. Missing or filtered details return 404. Ineligible actors receive 403 while demo mode is enabled. Discovery and synthetic creation return 404 while demo mode is disabled. [Local acceptance procedure](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/SHOWCASE_CHECKPOINT_1.md)

| Caller | Reads | Writes |
|---|---|---|
| Missing or invalid bearer, or disabled account | `401 INVALID_CREDENTIALS` | Same |
| Donor OWNER of a verified organisation | Own organisation, including history | Own organisation, subject to state and input checks |
| Donor MEMBER | Own organisation, including history | `403 FORBIDDEN` in own scope |
| Donor OWNER of a pending, rejected or suspended organisation | Own organisation, including history | `409 ORGANISATION_STATE_CONFLICT` in own scope |
| Donor with no matching membership | Empty list, `404 NOT_FOUND` for detail | `403 FORBIDDEN` for create and `404 NOT_FOUND` for ID-scoped operations |
| Active administrator | All organisations with restricted detail | `403 FORBIDDEN` |
| Recipient or collector | `403 FORBIDDEN` | `403 FORBIDDEN` |

Missing and out-of-scope donations and locations use the same `404 NOT_FOUND` for scoped donor lookups. Admin read access does not grant access to the private location record. Mutation body limits are 8 KiB, including streamed requests. Malformed input returns a sanitized `422 INVALID_INPUT`. Oversize bodies return `413 REQUEST_TOO_LARGE`. A list page, detail or mutation encountering an in-scope donation with a missing declaration returns a generic `503 DEPENDENCY_UNAVAILABLE`. All responses use `Cache-Control: no-store`.

**Create.** Submit `POST /donations` with an `Idempotency-Key` header. The example uses fictional dates relative to a demo clock.

On revision `0006`, omitting `preparation_at` or sending JSON `null` records unknown preparation. Both use the same idempotency fingerprint. Timestamped requests retain their existing fingerprint, including normalized UTC and allergen ordering. The pickup deadline and food declaration remain required.

```json
{"food_name":"Rice and dal","category":"COOKED_VEG","total_servings":150,"location_id":"<uuid>","preparation_at":"2026-11-26T08:00:00Z","collection_deadline":"2026-11-26T09:00:00Z","safety":{"storage_requirement":"HOT_CONTROLLED","handling_declaration":"Synthetic demo only","allergen_codes":[],"allergens_known":true,"attested":true}}
```

Success returns `201`, `Location: /api/v1/donations/{id}`, and the creation receipt `{"id":"<uuid>","lifecycle":"OPEN","created_at":"<UTC timestamp>"}`. Fetch the current donation using the detail route. Donor declarations provide no food safety certification or guarantee of allergen absence.

**List and detail.** List parameters are `limit` (1–100, default 20), `offset` (0–10000, default 0), `lifecycle` and `category` (exact codes above). The filters combine with AND. Results are ordered by `created_at DESC, id DESC`. The response is `{"items":[],"limit":20,"offset":0,"total":0}`, with `total` counting all matching scoped rows from the same snapshot, including for an empty page.

Each item contains `id`, `donor_org_id`, `location_id`, `food_name`, `category`, `lifecycle`, `total_servings`, `reserved_servings`, `completed_servings`, `available_servings`, `preparation_at`, `collection_deadline`, `deadline_elapsed`, `created_at`, `updated_at`, and `safety`. Unknown preparation appears as `preparation_at: null` and makes the donation ineligible under the future automatic matching policy. The safety summary contains `storage_requirement`, `allergen_codes`, `allergens_known`, and `donor_attested_at`. Detail adds `safety.handling_declaration` as text for the owning organisation or `null` for admins. Both projections exclude addresses, location labels, coordinates, user information and audit metadata.

`available_servings` is the total minus reserved and completed servings. The optional `lifecycle` filter uses the stored value. Optional `view=active` selects open donations with a future server deadline and servings available or reserved for pickup. `view=history` selects the complement, including fully completed, expired, cancelled and closed donations. The view combines with existing filters before counting and paging. Omitting the view preserves the existing list behavior. `deadline_elapsed` reports the server clock comparison. These views and the donor's display labels leave stored lifecycle unchanged.

**Edit.** `PATCH /donations/{id}` returns the resulting detail. Send at least one editable top-level field from the creation payload or a nested `safety` patch. Omitting `preparation_at` preserves the existing value. Explicit `null` clears it. Other explicit nulls, extra fields and server-managed fields are invalid. The server merges the patch into the locked record and validates the complete result. The existing listing must still be `OPEN` and within its deadline, and both counters must be zero.

Substantive changes to food name, category, preparation time, collection deadline or any declaration value require `safety.attested: true`. For food-field edits, the safety patch may contain only that confirmation. This is valid only alongside an actual food edit. Quantity and location alone require no new attestation. The allergen array is a set for comparison. A refreshed attestation advances the parent update time and the declaration update and attestation times to the same server timestamp. An audit event lists the changed fields and includes `attested` when that refresh occurs. A valid no-op changes no time or audit history. Concurrent PATCHes merge under lock. When successful edits change the same field, the last write wins. PATCH offers neither optimistic concurrency nor an idempotent replay guarantee. After an ambiguous response, fetch current detail before resubmitting.

**Cancel.** `POST /donations/{id}/cancel` requires an `Idempotency-Key` and the JSON body `{}`. Success returns `200` with `{"id":"<uuid>","lifecycle":"CANCELLED","cancelled_at":"<UTC timestamp>"}`. The transition preserves counters and records `OWNER_CANCELLED`. An elapsed or terminal listing returns `409 DONATION_STATE_CONFLICT` for a new attempt, including a new key on a cancelled donation. Nonzero counters on an otherwise eligible listing return `409 DONATION_QUANTITY_CONFLICT`. Only an earlier successful matching key within the replay window returns its receipt.

**Keyed replay.** Send exactly one key of 1–128 characters from `[A-Za-z0-9._~-]` on create and cancel. Keys are scoped to actor and operation for 24 hours. A successful retry returns the original status and immutable receipt with `Idempotency-Replayed: true`. Fresh successes send `false`. The creation receipt describes the original creation even after editing or cancellation. The server rechecks current authorization and scope before replay. A live same-scope key used with a different request returns `409 IDEMPOTENCY_CONFLICT`. A failed transaction leaves the key reusable. After expiry, treat the key as a fresh attempt.

See the [local donation API acceptance runbook](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/P2_2_DONATION_ACCEPTANCE.md) for synthetic verification.

## Recipient request management

| Caller | Reads | Writes |
|---|---|---|
| Missing or invalid bearer token, or disabled account | `401 INVALID_CREDENTIALS` | Same |
| Recipient OWNER of a verified organisation | Own organisation, including history | Allowed within own scope |
| Recipient MEMBER | Own organisation, including history | `403 FORBIDDEN` in scope |
| Recipient OWNER of a pending, rejected or suspended organisation | Own organisation, including history | `409 ORGANISATION_STATE_CONFLICT` in scope |
| Recipient without a matching membership | Empty list and `404 NOT_FOUND` for detail | `403 FORBIDDEN` on create, `404 NOT_FOUND` for ID-scoped writes |
| Active administrator | Restricted projection across recipient organisations | `403 FORBIDDEN` |
| Donor or collector | `403 FORBIDDEN` | `403 FORBIDDEN` |

Missing and out-of-scope requests and locations return the same `404 NOT_FOUND` in scoped lookups. Recipient organisation comes from membership. An opaque `location_id` carries no permission to access the private location endpoint. All responses use `Cache-Control: no-store`.

**Create.** `POST /requests` requires `location_id`, `requested_servings`, `capacity_servings`, `urgency`, `accepted_categories`, `supported_storage`, `excluded_allergens`, `availability_start`, `availability_end` and `max_distance_km`. The serving fields are positive JSON integers up to 2147483647, with capacity at most demand. Category and storage arrays must be nonempty. An explicit empty allergen exclusions array means no exclusions were declared. Food safety and allergen guarantees are outside this contract. Compatibility arrays use the exact codes above, reject duplicates, and are treated as sets with sorted output.

Availability timestamps require an explicit offset and at most six fractional digits. The API normalizes them to UTC. The start must strictly precede the end, and the end must be strictly in the future at publication. Future and already-started windows are allowed. A successful create initializes lifecycle to `OPEN` and counters to zero. The `201` receipt is `{"id":"<uuid>","lifecycle":"OPEN","created_at":"<UTC timestamp>"}`, with `Location: /api/v1/requests/{id}`.

Create and edit parse bounded raw JSON before floating-point conversion. Distance must be an unquoted, finite number from 0.001 through 99999.999 with at most three decimal places after exponent expansion. For example, `1.0000` fails and `1e0` is equivalent to `1`. Distance is returned as a JSON number, and the storage maximum is independent of future operational distance policy. Malformed JSON, duplicate object keys, nulls, server-managed fields and invalid merged values return `422 INVALID_INPUT`. Oversize POST and PATCH bodies, including streams, return `413 REQUEST_TOO_LARGE`. The limit is 8 KiB.

**List and detail.** List filters are `limit` (1–100, default 20), `offset` (0–10000, default 0), `lifecycle` and `urgency`. The latter two match exact stored codes and combine with AND. `{"items":[],"limit":20,"offset":0,"total":0}` returns the scoped filtered total and the page from the same snapshot. Order is `created_at DESC, id DESC`.

List items and detail contain all ten create fields plus `id`, `recipient_org_id`, `reserved_servings`, `completed_servings`, `remaining_capacity_servings`, `lifecycle`, `created_at`, `updated_at`, `availability_not_started` and `availability_elapsed`. The projection excludes private addresses, labels, coordinates, user information and audit metadata. Remaining capacity is `min(requested_servings, capacity_servings) - reserved_servings - completed_servings`. One UTC clock reading sets the flags with `now < availability_start` and `now >= availability_end`. Capacity and flags convey no matching eligibility. An elapsed `OPEN` row keeps its slot until P2.5 transitions its lifecycle.

**Edit.** Send at least one create field in `PATCH /requests/{id}`. The service checks the existing lifecycle, existing window and counters before merging the patch into the locked row. It validates the merged capacity and time window, and checks ownership and slot availability for a location move. Two OPEN requests cannot share a recipient organisation and location. Occupied create and move destinations return `409 OPEN_REQUEST_CONFLICT`. The original location and history survive a failed move. Equivalent decimals, timezone offsets and array order are no-ops. A no-op returns detail and preserves timestamps and audit history. Concurrent PATCHes merge under lock. The last successful write to the same field wins. PATCH provides neither optimistic concurrency nor replay guarantees. Fetch current detail after an ambiguous outcome.

**Cancel.** `POST /requests/{id}/cancel` requires `{}` and an idempotency key. The `200` receipt is `{"id":"<uuid>","lifecycle":"CANCELLED","cancelled_at":"<UTC timestamp>"}`. Cancellation preserves quantities and history and releases the slot with the lifecycle transition. Fresh edits and cancellations return `409 REQUEST_STATE_CONFLICT` for a terminal or elapsed request (including cancellation with a new key after cancellation) and `409 REQUEST_QUANTITY_CONFLICT` when otherwise eligible with nonzero counters. Phase 3 will revisit both guards when reservation history is available.

**Keyed replay.** Create and cancel accept exactly one `Idempotency-Key` of 1–128 characters from `[A-Za-z0-9._~-]`. Successful keyed retries return their original status, body and creation Location for 24 hours and use `Idempotency-Replayed: true`. Fresh successes use `false`. The server rechecks current authorisation and scope. An exact create retry can replay after a move or cancellation. A different canonical payload with a live same-scope key returns `409 IDEMPOTENCY_CONFLICT`. At expiry, the key follows fresh-action rules. Failures leave keys reusable. Database and invalid stored receipt errors use sanitized `503 DEPENDENCY_UNAVAILABLE`.

See the [local request API acceptance runbook](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/P2_3_REQUEST_ACCEPTANCE.md).

## Representative contracts

Allocation response fields: `id`, `donation_id`, `request_id`, `allocated_servings`, `state`, `score`, `score_breakdown`, `algorithm_version`, `offer_expires_at`, `distance_kind` (STRAIGHT_LINE or ROAD), `distance_km` nullable, `created_at`, `completed_at` nullable. Before acceptance no precise pickup address/coordinates. Do not return OTP digest or private safety/admin notes.

Acceptance requires the authorized recipient, an unexpired offer, current eligibility and the offer's existing reservation on both resources. A fully reserved donation can show `available_servings: 0` and still accept the offer. A state, eligibility or reservation conflict returns 409. Idempotent retries do not reserve or count servings again.

Notification responses include `id`, `title`, `message`, `resource_type`, `resource_id`, `created_at` and nullable `read_at`. A null `read_at` means unread. Offers notify the recipient side, acceptance notifies the donor side, and cancellation, expiry and completion notify both sides. Create rows only for active users on the relevant side who are authorized to view the allocation. Rows are visible after the allocation transaction commits. Read/unread updates to missing or other users' notifications return 404. Inbox and push payloads omit OTPs and precise pickup details. The inbox works without Expo Push or any external notification service.

OTP generation body: `{"purpose":"DIRECT"}`. Response: `{"code":"012345","expires_at":"<UTC>","purpose":"DIRECT"}` example only. Verify body: `{"purpose":"DIRECT","code":"012345"}`. Code is string (leading zeros preserved). Success response includes allocation state and completion timestamp (or IN_TRANSIT for pickup). Never put OTP in logs, notifications or query parameters. Direct: donor issues, recipient verifies. Collector: donor issues PICKUP, collector verifies; recipient issues DELIVERY, collector verifies. OTP confirms handover, not safety.

Analytics response: `completed_servings`, `completed_allocations`, `allocated_servings` (current reserved + completed), `scope`, `data_mode` DEMO/LIVE, period filters and denominator fields for rates. Never count offered portions as completed. Simulation: seed, donor_count, recipient_count, donation_count, algorithm list; validate bounds (initial cap 100 donors/recipients, 1000 donations; cap runtime and graph size separately). Result includes actual measured runtimes, allocated totals, proxy distances, seed, generator and algorithm versions. No live table updates.

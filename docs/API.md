# FoodBridge API

The FastAPI backend serves JSON under `/api/v1`. Protected routes require an `Authorization: Bearer <access_token>` header. Timestamps use ISO 8601 in UTC.

## Accounts and organisations

| Endpoint | What it does |
| --- | --- |
| `POST /auth/register` | Create a donor or recipient account |
| `POST /auth/login`, `POST /auth/refresh` | Sign in or renew a session |
| `POST /auth/logout` | Revoke a refresh session |
| `GET /users/me` | Get the signed-in account |
| `GET /users/me/organisation`, `POST /organisations` | Get or create the account's organisation |
| `GET /organisations/{id}`, `PATCH /organisations/{id}` | View or edit the organisation profile |
| `GET /organisations/{id}/contact`, `PATCH /organisations/{id}/contact` | View or edit contact details and the phone-sharing preference |
| `GET /organisations/{id}/primary-location`, `POST /organisations/{id}/verification-submissions` | Read or save a primary location. Recipient submissions enter review when required. |
| `GET /organisations/verification-queue`, `POST /organisations/{id}/verify` | Review recipient organisations and record a decision as an administrator |
| `GET /users/me/home` | Get active pickups and the organisation's confirmed pickup count |

## Discovery and donations

| Endpoint | What it does |
| --- | --- |
| `GET /geography/place-search` | Search for a place using `query` |
| `GET /discovery/recipient-organisations`, `GET /discovery/recipient-organisations/{id}` | Find verified recipient organisations that opted into discovery |
| `GET /donations/discovery`, `GET /donations/discovery/{id}` | Browse available donations as a verified recipient |
| `GET /donations`, `POST /donations` | List an organisation's donations or post a new one |
| `GET /donations/{id}`, `PATCH /donations/{id}` | View or edit an eligible listing |
| `POST /donations/{id}/cancel` | Cancel an eligible listing |

Posting a donation requires `location_id`, `items` (1 to 10), and `collection_deadline`. Each item has a name and can include a category. `photo_base64` is optional. Nearby discovery supports `radius_km` values of 5, 10, 25, and 50. Donation discovery also accepts a `category` filter.

## Reservations and pickup

| Endpoint | What it does |
| --- | --- |
| `GET /reservations`, `POST /reservations` | List recipient pickups or reserve a whole donation by `donation_id` |
| `GET /reservations/{id}` | View a recipient's pickup details |
| `GET /reservations/{id}/directions` | Get directions for an active pickup |
| `POST /reservations/{id}/cancel` | Release an active reservation |
| `GET /donations/{id}/reservations`, `GET /donations/{id}/reservations/{pickup_id}` | View pickups for a donor's listing |
| `GET /reservations/{id}/otp` | Get the current pickup-code status |
| `POST /reservations/{id}/otp/issue` | Generate a pickup code as the donor |
| `POST /reservations/{id}/otp/verify` | Confirm pickup as the recipient with the `issuance_id` and six-digit `code` |

Paginated lists use `limit` and `offset`. Donation and reservation lists accept `view=active` or `view=history`. Donation and reservation creation and cancellation, pickup-code issuance and verification, and organisation verification writes require an `Idempotency-Key`. Reuse the key when retrying the same request.

## Health and errors

`GET /health` checks if the API is running. `GET /ready` checks whether it can handle application requests. Errors from application endpoints use an `error` object with a code, message, and request ID. Common responses include `401` for missing or invalid authentication, `403` for denied access, `409` for conflicting actions, and `422` for invalid input.

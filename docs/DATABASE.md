# FoodBridge database

FoodBridge uses MySQL with SQLAlchemy models and Alembic migrations. The database stores accounts, donation listings, reservations, and completed pickups.

| Tables | What they store |
| --- | --- |
| `users`, `organisations`, `organisation_members` | Accounts, organisation profiles, memberships, and verification status |
| `refresh_sessions` | Digests and expiry information for refresh sessions |
| `locations`, `organisation_primary_locations` | Saved locations and each organisation's selected pickup or discovery point |
| `donations` | Food items, optional JPEG photo, pickup location, deadline, and listing status |
| `reservations` | Links a donation to a recipient organisation and records the pickup status and expiry |
| `pickup_geo_snapshots` | The pickup location captured when the donation is first reserved |
| `reservation_otp_issuances`, `reservation_otp_attempts` | Pickup-code digests, expiry, and verification results |
| `idempotency_keys`, `audit_logs` | Request receipts for safe retries and records of key actions |

A donation can have several reservation records over time, with at most one active reservation. The pickup snapshot stays attached to the donation when an organisation changes its saved location. Confirming a pickup consumes its code and updates the reservation and donation in one transaction.

[SQLAlchemy models](../backend/app/models) · [Alembic migrations](../backend/alembic/versions)

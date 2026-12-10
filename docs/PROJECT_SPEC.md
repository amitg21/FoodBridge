# FoodBridge — product requirements

## Approved product vision

**Bridging surplus and need.** FoodBridge connects verified food donors with nearby verified food distribution organisations for simulated direct pickup of fictional surplus food. Distributors are existing recipient organisations. The Android-first showcase combines geographic discovery, direct serving reservations, cancellation and expiry, authorised pickup details, a donor-issued in-app OTP and completed-pickup history. [Active roadmap](../ROADMAP.md#active-roadmap--direct-pickup-showcase) · [Approved requirements traceability matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

| Area | Active requirement |
| --- | --- |
| Identity and compatibility | Maintain organisation-scoped authentication, onboarding, membership and verification. Administrators verify organisations through the existing authorised workflow. Preserve historical request and declared-donation data and APIs. |
| Listings and reservations | Keep the synthetic donation form to meal name, meal type/category, servings, pickup location and pickup deadline. Verified recipients reserve servings directly. Preserve cancellation, expiry, exactly-once release, immutable pickup snapshots and the permanent edit freeze after a reservation. Donations shows actionable listings, including fully reserved ones awaiting pickup. History shows fully completed, expired, cancelled and closed donations. |
| Handover | The donor owner issues a short-lived in-app OTP for an existing reservation. The recipient owner verifies it with current authorisation. Limit attempts across reissues and record completion once with an atomic serving transfer. Account-isolated mobile memory can retain a valid code, with fresh server status required before redisplay after navigation, backgrounding, account switch or a connectivity interruption. |
| Geography | Donors discover nearby or same-city verified recipients. Recipients discover nearby eligible donations. Both use server-scoped map and list results. Checkpoint 4 requires a validated synthetic primary place for both organisation roles before verification submission, with a movable pin, manual selection and Manage Organisation. Use the primary place as the default discovery origin and expose only coarse geographic results. Reveal precise pickup details and directions through an authorised pickup to its immutable destination. [Onboarding and compatibility rules](FOODBRIDGE_VISION_PROPOSAL.md#checkpoint-4-organisation-location-onboarding) |
| Final showcase | Provide organisation-scoped Home dashboards with backend-derived completed servings and confirmed pickup counts, consistent emerald branding, accessible navigation and a reproducible Android walkthrough. Evaluate an installable build as a separate release decision. |

### Approved finished screen inventory

| Area | Donor | Recipient |
| --- | --- | --- |
| Home | Listing and pickup summaries, confirmed statistics, and shortcuts to post/manage food and discover verified organisations. | Pickup summaries, confirmed statistics, and shortcuts to Browse and Pickups. |
| Listings and discovery | Donations and History, five-field post/edit form, listing details and reservation balances, recipient organisation map/list and coarse detail. | Browse map/list with city, distance, category and availability, listing details, reservation quantity and recovery. |
| Handover | Scoped active reservation detail, OTP issue and reissue, and terminal history. | Active pickups and history, cancellation and recovery, private details and directions, OTP entry and completion outcome. |
| Shared | Welcome, registration, sign-in, Profile, organisation management and verification, scoped saved places, map and manual location selection, offline/error/accessibility states, and sign-out. | Same shared flows, with manual city selection available when the organisation has no saved location. |

In Checkpoint 5, Home becomes the default authenticated root. Donor tabs are **Home, Donations, History, Profile**. Recipient tabs are **Home, Browse, Pickups, Profile**. Checkpoints 3 and 4 keep the accepted navigation.

### Release boundary and evidence

Use fictional accounts, organisations and locations. The showcase excludes real collection, public deployment, real-world food safety or impact claims, continuous tracking, public home addresses, payments, event surplus prediction, QR or SMS handover, and mandatory external datasets or paid services. Request-driven demand forms, offers, automatic allocation and rematching were superseded by direct pickup. Collector logistics, advanced simulations, notification inbox and push, and a full administrator dashboard stay deferred beyond the showcase.

Final release acceptance must trace the relevant matrix rows to evidence. Demonstrate both geographic views on Android 13, reserve a split donation without over-allocation, recover from unavailable map or routing services with the list, confirm a pickup exactly once and reconcile both organisation dashboards with committed MySQL results. Retain the native Windows PowerShell 5.1 and USB ADB workflow. Checkpoints 1 through 3 remain accepted and frozen. [Approved traceability matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

## Historical product specification

The original requirements, release gates and scenarios below are retained as history. Their disposition is documented in the approved traceability matrix.

## Product definition
Tagline: Bridging surplus and need. FoodBridge helps verified food donors offer surplus food to recipient organizations, allocate available servings intelligently, coordinate collection and record confirmed handovers. Android first, cross-platform architecture. No required outside dataset. Prototype works with synthetic organizations and self-entered coordinates; actual food rescue depends on participating organizations and authorized operations.

## Personas and permissions
| Role | Can do | Cannot do |
|---|---|---|
| Donor | Manage own organization/location, create own donations, see allocations, issue direct/pickup OTP, cancel uncollected allocations | View other donors' private listings, accept for recipients, self-verify |
| Recipient | Manage own requests, accept/reject/cancel own offers, see assigned pickup details, verify direct OTP or issue delivery OTP | Alter donor supply, see unrelated addresses, self-verify |
| Collector (later) | View/accept own assigned task, update permitted collection states, verify pickup/delivery OTP | Browse all donors, approve orgs, alter allocated quantity |
| Admin | Verify organizations, assign collectors, resolve exceptions, review audit data, run synthetic simulations | Bypass OTP completion or modify confirmed history without explicit audited correction design |

Users have one primary role in MVP; organization memberships scope resource access. Admin/collector accounts are provisioned/approved by an admin; no self-elevation. Verified organizations only may publish active donation or request records. Use fictional organization names, coordinates and identities while developing.

## Functional requirements
- FR01 Identity: normalized unique email, password-based login, session refresh/logout, role and organization scope. Pending users can update onboarding profile but cannot transact.
- FR02 Donor listing: food name, category, total integer servings, preparation timestamp, storage/handling declaration, allergens or explicit unknown, pickup location, collection deadline, donor attestation and status. Optional image later; never use image analysis to certify safety. Only editable before reservation or through explicit cancellation.
- FR03 Recipient request: desired integer servings, urgency low/medium/high, accepted categories, storage capability, known allergen restrictions, collection capacity, location, availability window, maximum acceptable approximate distance, status. One active request per organization/location in MVP to prevent duplicated capacity accounting; later shared capacity modeled explicitly.
- FR04 Matching: exclude ineligible pairs first and score eligible candidates using configurable normalized factors. Allocate partial quantities and create time-limited offers that reserve supply and demand. Disclose reasons and distance approximation. Acceptance checks current eligibility and the existing reservation with no additional unreserved quantity required. Rejection, expiry or cancellation before pickup releases the reservation and triggers bounded rematching.
- FR05 Direct handover: accepted allocation; donor displays six-digit in-app OTP, authorized recipient enters it; correct unexpired code atomically completes allocation. No SMS, QR, real payment or third-party verification dependency. Failed attempts rate limited; completed allocation cannot be replayed.
- FR06 Collection (later): admin assigns authorized collector to accepted allocation; separate pickup and delivery confirmations; post-pickup exceptions reviewed by admin. Route estimates advisory. Never require a person to visit an unsafe location or collect food when procedures are uncertain.
- FR07 Notifications: the MVP includes a FastAPI/MySQL inbox for donation offers, allocation acceptance, cancellation, expiry and completion. Users can mark their own notifications read or unread. The inbox uses no external notification service. Optional remote push through Expo Push is Phase 6, with sensitive details excluded from push payloads.
- FR08 Impact: completed allocation count and completed servings; no claim of unique people fed, actual waste avoided or emissions without supporting data. Distinguish allocation vs completion and live vs synthetic.
- FR09 Simulation: deterministic seed, configurable counts, synthetic constraints and locations; same matching logic, separate persistence/in-memory fixtures, no real notifications. Compare baseline, greedy and graph optimizer. Show results with seed/config/version and synthetic label.
- FR10 Admin: verify/disable organization, approve collector, view authorized audit and exception queue. Disable prevents new transactions; active handovers reviewed rather than blindly cancelled.

## Screen inventory
Common: welcome, login/register, profile, pending verification, notifications, settings, help and error/offline states. Donor: home, create/edit donation, active listings, details with allocation status, OTP issue/display, history/impact. Recipient: home, demand form, offer inbox/details, accept/reject, pickup details, OTP verification, history. Collector (later): assigned tasks, task detail, map/route, pickup and delivery verification. Admin: verification queue, monitoring, exception review, collector assignment, simulation and benchmark report. One app, role-specific navigation.

## Primary use case and edge cases
Synthetic caterer posts 150 servings. Verified recipient A requests 60, B 80, C 45. Assuming all eligible with capacity matching demand and A>B>C scores, greedy offers 60/80/10. B rejects before pickup; its 80 is released; C can receive up to 35 more if request and capacity still valid; remainder stays available if no other eligible recipients. Offer expiry and donor cancellation follow same release rules. OTP completion increments only completed quantity; offered/reserved food is not counted as rescued.

## Safety, privacy and accessibility
FoodBridge stores declarations and rejects unknown/incompatible information conservatively; it cannot determine actual food safety. Real pilot needs appropriate food-handling procedures, verification, local regulatory review, and adult authorized collection partners. No real personal data or real food collection during development. Do not expose precise pickup coordinates to unassigned users. Collect minimum data, allow permission denial and manual coordinates, redact logs, use HTTPS outside local testing, and secure secrets. Provide readable text, labels, touch targets, loading/empty/error states and offline read-only display. Use plain-language reasons for ineligibility; do not represent urgency as a medical determination.

## Release scope
MVP (Gate 4): FR01–05, the FR07 in-app inbox and FR08 confirmed impact. V2: FR06 collection, maps and routing, plus the optional Expo Push portion of FR07. V3: FR09 advanced optimization, benchmarks, polished analytics, APK and docs. No event prediction or historic event datasets, QR/SMS OTP, compulsory AI, payments, or mandatory external NGO/event data.

## Success criteria
A clean local setup runs on Windows and a physical Android 13 device. Synthetic organizations create supply and demand, receive a feasible split, reject an offer and rematch, finish via OTP, and view accurate confirmed counts. Donor and recipient inboxes display relevant offer and allocation updates with persistent read/unread state. No negative balances, replayed confirmation, or cross-org data disclosure. Matching, OTP and the inbox work without external services. Benchmark results are measured and reproducible; real impact is not implied.

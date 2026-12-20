# FoodBridge

FoodBridge is an Android app that connects food donors with nearby verified recipient organisations. Donors list available food, a recipient reserves the whole donation, and both sides record the pickup when the recipient enters a six-digit code from the donor.

This portfolio showcase uses fictional organisations, listings, and simulated handovers.

[Download the signed Android APK](https://github.com/amitg21/FoodBridge/releases/latest/download/FoodBridge-arm64-v7.apk) · [View the latest release](https://github.com/amitg21/FoodBridge/releases/latest)

## Get started

1. Sign in to GitHub with access to this private repository, then download `FoodBridge-arm64-v7.apk` to an ARM64 Android phone. Open it from **Downloads**, choose **Install**, and open **FoodBridge**. The signed app was tested on Android 13 over mobile data.
2. Select **Create an account**, choose **Donor** or **Recipient**, and enter an organisation name, email, and password. Sign in and complete your organisation profile.
3. Open **Location**, search for a place or move the map pin, then select **Confirm location**. For a two-account demo, use fictional pickup points in the same city and within the selected radius.
4. Donors can post once their location is confirmed. A recipient organisation needs administrator approval before it can browse or reserve donations. Use a previously approved demo recipient or ask the showcase administrator to review your organisation.

Sign-in, listings, reservations, and pickup confirmation require an internet connection and an available hosted backend.

## Post, reserve, and hand over food

| Role | What to do |
| --- | --- |
| Donor | On **Home**, select **Post food**. Add one or more items, optional meal types and a photo, and a pickup deadline. Open **Donations** to view active listings and manage eligible edits or cancellations. **Discover recipient organisations** shows nearby verified recipients that opted into discovery. |
| Recipient | Open **Browse** and use the radius or meal-type filter. Select a marker or listing, open the donation, and tap **Reserve** to hold the entire donation. **Pickups** shows the active reservation, pickup deadline, and directions. Use **Cancel pickup** if you need to release an active reservation. |
| At handover | The donor opens the reserved donation and taps **Generate code**. The recipient enters the six-digit code in **Pickups** and taps **Confirm pickup**. The completed handover appears in both histories and adds one **Confirmed pickups** count on each organisation’s **Home**. |
| Administrator | Sign in with an administrator account to review recipient verification requests. Approve or decline an organisation from the in-app queue. |

## Features

- **Map and list discovery.** Donors find eligible recipient organisations and recipients find available donations using their saved location. Nearby radius options are 5, 10, 25, and 50 km. List results stay available if the map fails to load.
- **Multi-item listings and exclusive reservations.** A donation can include several food items and an optional photo. One recipient organisation holds the full donation at a time. Pickup deadlines control availability, and a published donation retains its original pickup location when the donor updates their profile location.
- **Pickup privacy.** Discovery shows approximate areas. The assigned recipient gets the exact destination and a **Directions** link for an active pickup. Each organisation can choose to share its phone number with the assigned pickup partner from **Profile**.
- **One-time pickup confirmation.** The donor issues a time-limited code in the app. A successful confirmation completes the reservation and records the handover once.
- **Separate dashboards and history.** Donor **Home** links to **Donations** and **History**. Recipient **Home** links to **Browse** and **Pickups**. Each organisation sees its own active pickups, recent handovers, and confirmed pickup total.
- **Organisation profiles and approval.** Edit the organisation name and contact information, update the saved location, and check recipient verification status from **Profile**.

## Screenshots

| Donor Home | Recipient Home | Pickup history |
| :---: | :---: | :---: |
| <img src="docs/screenshots/04-donor-home.png" width="250" alt="Donor Home with Post food, recipient discovery, and completed handovers"> | <img src="docs/screenshots/05-recipient-home-confirmed.png" width="250" alt="Verified recipient Home with Browse food, active pickups, and completed handovers"> | <img src="docs/screenshots/03-pickup-confirmed.png" width="250" alt="Recipient pickup history with completed and expired reservations"> |

| Donor discovery | Browse food |
| :---: | :---: |
| <img src="docs/screenshots/01-donor-discovery.png" width="250" alt="Donor discovery with nearby radius controls, a map, and a verified recipient"> | <img src="docs/screenshots/02-recipient-browse.png" width="250" alt="Recipient Browse with radius controls, meal-type filters, a map, and an available donation"> |

The map screenshots come from the Expo Go walkthrough. The signed APK uses MapLibre and OpenFreeMap.

## Technology

FoodBridge uses React Native, Expo Router, and TypeScript on Android, with a FastAPI backend and a MySQL database hosted on Railway.

[Architecture](docs/ARCHITECTURE.md) · [API contract](docs/API.md) · [Database contract](docs/DATABASE.md)

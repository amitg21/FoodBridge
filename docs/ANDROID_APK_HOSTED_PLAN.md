# FoodBridge standalone Android APK

The deliverable is a signed APK for `com.amitg21.foodbridge` that installs directly on Android and connects to a hosted FoodBridge API over HTTPS. A reviewer can register a fictional donor or recipient account and run the nearby discovery, reservation and OTP pickup flow using mobile data after any required recipient approval. This plan covers matrix rows **2-4, 8, 10-11, 13-19, 26, 28, 32, 34-37**. [Requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

## Hosting design

Use **Railway Free** for the low-traffic portfolio showcase. Put one FastAPI service and one MySQL service in the same project and environment. Give the API a Railway-generated HTTPS domain and keep MySQL on private networking with a persistent volume. Use one FastAPI worker initially so the current process-local throttles see all requests. Bind to Railway's `PORT` and use `/api/v1/ready` as the deployment health check. [Railway Free plan](https://docs.railway.com/pricing/free-plan) · [Railway networking](https://docs.railway.com/networking) · [Railway MySQL](https://docs.railway.com/databases/mysql) · [Health checks](https://docs.railway.com/deployments/healthchecks)

```mermaid
flowchart LR
    A[FoodBridge APK] -->|HTTPS| B[Railway FastAPI service]
    B -->|Private network| C[Railway MySQL]
```

Use a fresh `foodbridge_showcase` database with synthetic accounts, organisations, locations and food photos. Provision separate runtime and migration credentials. Keep service secrets, JWT signing and OTP signing values outside the repo. Keep the APK signing key under the owner's control and distribute reviewer credentials privately.

The Free plan does not require a card. Its monthly US$5 resource credit covers both services and their storage. Services can sleep and wake on demand, and Railway pauses them when the credit runs out. The database volume is limited to 0.5 GB. Stay on Free, monitor usage and rehearse the APK flow after both services have slept. [Railway Free limits](https://docs.railway.com/pricing/free-plan) · [Serverless sleep](https://docs.railway.com/deployments/serverless)

## Backend configuration and verification

The hosted backend uses explicit HTTPS ingress, shared registration/auth quotas, distinct runtime and migration identities, and request-triggered maintenance. Donors and recipients self-register, and administrators use the restricted provisioning CLI. Recipient approval remains required for browsing and reservations. The guarded `showcase` migration command applies the existing revisions to a fresh private database. Confirm the Linux build and schema, the five-second mobile timeout during cold starts, and data persistence after deployment. [Railway runbook](RAILWAY_DEPLOYMENT.md)

## Build and acceptance

Configure `EXPO_PUBLIC_API_BASE_URL` with the verified hosted URL ending in `/api/v1`. Enable `FOODBRIDGE_ANDROID_RELEASE=1` and supply the restricted `FOODBRIDGE_ANDROID_MAPS_KEY` for the APK's package and signing certificate. Expo Go's bundled map configuration does not carry over to a standalone build. Generate the native project from the locked dependencies, build the release APK with its JS bundle embedded, sign it with the FoodBridge key, then verify the package identity and certificate with `apksigner verify --print-certs`. Record a SHA-256 file checksum. [Expo Maps configuration](https://docs.expo.dev/versions/v58.0.0/sdk/map-view/) · [Android APK signing](https://developer.android.com/tools/apksigner)

Google requires a billing account for the Maps SDK for Android. The current map uses the standard native SDK without a cloud map ID. Google lists the standard India Maps SDK SKU at zero cost and bills cloud-styled maps with a map ID under a separate SKU. [Maps SDK billing](https://developers.google.com/maps/documentation/android-sdk/usage-and-billing) · [India pricing](https://developers.google.com/maps/billing-and-pricing/india) · [Cloud styling billing](https://developers.google.com/maps/documentation/android-sdk/cloud-customization/setup)

| Check | Acceptance |
| --- | --- |
| Hosted runtime | HTTPS liveness and readiness pass. A misconfigured deployment or stale schema fails readiness. Donors and recipients can register and sign in. The administrator is created privately and recipient approval works. The database has a private address. A cold start recovers within the app's retry flow and the services fit the Free plan limits. |
| API boundaries | A donor can post without approval. An approved recipient can reserve one whole donation. Public, unauthenticated and unrelated accounts cannot read private pickup details. An already-issued OTP completes the pickup once and both Home counts reconcile. |
| Installed APK | Install the signed file on physical Android 13 and launch it from the app icon with the USB cable disconnected, Expo Go closed and Metro stopped. Use mobile data to sign in, load real map tiles, search for a location, and verify the donor-to-recipient flow. |
| Delivery | Provide the signed APK and checksum with sign-in and installation instructions. Get approval before attaching the APK to the GitHub release or sharing reviewer credentials outside the project. |

## Current status

Railway Free is selected. The owner confirmed D3 local regression of 740 backend and 143 mobile tests at the existing Expo pins. D4 will verify Linux and the isolated hosted database privately on Railway before public HTTPS. Cloud provisioning and D5 APK acceptance are pending. Expo previously generated the native project in an isolated Windows build directory, and the FoodBridge signing certificate is available locally. APK acceptance requires the hosted API, an approved map setup, successful native compilation and the mobile-data walkthrough. See the runbook for the MapLibre/OpenFreeMap card-free candidate. The `v0.4.0` Expo Go walkthrough remains available from the source release. [D3 local evidence](RAILWAY_DEPLOYMENT.md#d3-local-acceptance)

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

Package the approved MapLibre React Native renderer and OpenFreeMap Liberty basemap for D5 after reviewing mobile dependencies. Set `EXPO_PUBLIC_API_BASE_URL` to the verified Railway HTTPS URL ending in `/api/v1` and retain the release URL guard. The approved tile endpoint needs no key or billing account. Generate the Android project from the locked dependencies, build the release APK with its JS bundle embedded, sign it with the FoodBridge key, then verify the package identity and certificate with `apksigner verify --print-certs`. Record a SHA-256 file checksum. [MapLibre Expo setup](https://maplibre.org/maplibre-react-native/docs/setup/expo/) · [OpenFreeMap](https://openfreemap.org/) · [Android APK signing](https://developer.android.com/tools/apksigner)

| Check | Acceptance |
| --- | --- |
| Hosted runtime | HTTPS liveness and readiness pass. A misconfigured deployment or stale schema fails readiness. Donors and recipients can register and sign in. The administrator is created privately and recipient approval works. The database has a private address. A cold start recovers within the app's retry flow and the services fit the Free plan limits. |
| API boundaries | A donor can post without approval. An approved recipient can reserve one whole donation. Public, unauthenticated and unrelated accounts cannot read private pickup details. An already-issued OTP completes the pickup once and both Home counts reconcile. |
| Installed APK | Install the signed file on physical Android 13 and launch it from the app icon with the USB cable disconnected, Expo Go closed and Metro stopped. Use mobile data to sign in, load real map tiles, search for a location, and verify the donor-to-recipient flow. |
| Delivery | Provide the signed APK and checksum with sign-in and installation instructions. Get approval before attaching the APK to the GitHub release or sharing reviewer credentials outside the project. |

## Windows build from source

The default Expo Go configuration uses `react-native-maps`. The explicit `FOODBRIDGE_ANDROID_RELEASE=1` setting switches Metro to the tested MapLibre component and limits native autolinking to that map provider. It applies the MapLibre plugin, the accepted package ID and version code, the release permissions, and the Windows CMake path limit. The release requires an HTTPS API URL ending in `/api/v1` and uses keyless OpenFreeMap tiles. This build setup covers matrix rows **4, 8–11, 30, 34 and 37**. [Requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

In Windows PowerShell, create a short-path build copy from the reviewed mobile source. The copy includes Git-tracked and non-ignored mobile source files. Generated Android files, installed dependencies and local environment files stay outside the inputs.

~~~powershell
$repo = 'C:\Users\amitg\Projects\FoodBridge'
$release = Join-Path 'C:\workspace' ('b' + [Guid]::NewGuid().ToString('N').Substring(0, 3))
$sourceFiles = git -C $repo ls-files --cached --others --exclude-standard -- mobile/ |
    Sort-Object -Unique
if ($LASTEXITCODE -ne 0 -or -not $sourceFiles) { throw 'Could not list the mobile source.' }
New-Item -ItemType Directory -Path $release -ErrorAction Stop | Out-Null
foreach ($file in $sourceFiles) {
    $output = Join-Path $release ($file.Substring('mobile/'.Length))
    New-Item -ItemType Directory -Path (Split-Path -Parent $output) -Force -ErrorAction Stop | Out-Null
    Copy-Item -LiteralPath (Join-Path $repo $file) -Destination $output -ErrorAction Stop
}
Set-Location -LiteralPath $release -ErrorAction Stop
npm ci
if ($LASTEXITCODE -ne 0) { throw 'Could not install the locked mobile dependencies.' }
~~~

Use JDK 17 and the installed Android SDK with NDK `27.1.12297006`, CMake `3.22.1`, and Build-Tools `37.0.0`. Keep the short build-folder name above so Reanimated's nested native object paths fit the installed Windows Ninja limit. From that build copy, keep the release flag set through both prebuild and Gradle.

~~~powershell
$env:JAVA_HOME = 'C:\Program Files\Microsoft\jdk-17.0.21.102-hotspot'
$env:ANDROID_HOME = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
$env:FOODBRIDGE_ANDROID_RELEASE = '1'
$env:EXPO_PUBLIC_API_BASE_URL = 'https://api-production-26378186.up.railway.app/api/v1'
npx expo prebuild --platform android --no-install
if ($LASTEXITCODE -ne 0) { throw 'Android prebuild failed.' }
Set-Location -LiteralPath 'android'
.\gradlew.bat :app:assembleRelease --init-script '..\scripts\android-release-dependencies.init.gradle' '-PreactNativeArchitectures=arm64-v8a'
if ($LASTEXITCODE -ne 0) { throw 'Android release build failed.' }
~~~

The Gradle init script retains the Android dependency versions used by the accepted D5 build. For a machine with the Gradle distribution and all dependencies already cached, the Gradle command also supports `--offline`. Find the unsigned output at `android/app/build/outputs/apk/release/app-release-unsigned.apk` relative to the build copy. Keep the accepted signed D5 APK and its checksum for local delivery. Release signing and publication follow the owner's approval.

Run Expo Go from the repository's `mobile/` directory in a separate PowerShell session. Clear `FOODBRIDGE_ANDROID_RELEASE` in that session and use the existing USB launch workflow. [Windows and Expo Go setup](../README.md#test-mobile-authentication-on-android-13)

## Current status

Railway Free is the intended ongoing plan. D4 closed on Railway Trial after private Linux and MySQL verification, public HTTPS checks, the hosted Expo Go walkthrough and persistence across an API redeploy. Resource samples fit the published Free ceilings. The actual Free transition, sleep and wake checks, and database restore validation are pending. [D4 acceptance](RAILWAY_DEPLOYMENT.md#d4-acceptance-on-railway-trial) · [Trial to Free handover](RAILWAY_DEPLOYMENT.md#trial-to-free-handover)

D5 closed on 2026-12-20. Signed Android version code `7` passed the consolidated native module and signature checks. The owner confirmed the standalone mobile-data walkthrough on physical Android 13, including posting, reservation, handover, and exactly one confirmed pickup and history entry per account. The accepted APK and checksum are available for local delivery. Attaching the APK to a public release requires separate owner approval. The `v0.4.0` Expo Go walkthrough remains available from the source release. [D5 acceptance and local delivery](RAILWAY_DEPLOYMENT.md#d5-acceptance-and-local-delivery)

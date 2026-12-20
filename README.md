# FoodBridge
**Bridging surplus and need.** FoodBridge connects food donors with nearby verified recipient organisations. A donor posts surplus food, a recipient reserves the whole donation, and a six-digit code confirms the handover.

**`v0.4.0` is the Checkpoint 5 source release.** The Android walkthrough passed on Expo Go. The redesign adds role-specific Home dashboards, editable profile contact details, optional phone sharing during pickups and a single saved location. The backend also passed hosted showcase acceptance on Railway Trial. The signed APK is tracked separately. [GitHub release](https://github.com/amitg21/FoodBridge/releases/tag/v0.4.0) · [Checkpoint 5 acceptance](docs/SHOWCASE_CHECKPOINT_5.md) · [D4 acceptance](docs/RAILWAY_DEPLOYMENT.md#d4-acceptance-on-railway-trial)

**Checkpoint 4 accepted on 2026-12-12.** Both roles configure a validated primary location, discover eligible organisations or donations in map and list views, and use authorised directions tied to the original pickup. The Android walkthrough passed and both MySQL schemas reached `0010`. The development migration preserved 417 rows across 13 original tables. [Checkpoint 4 acceptance](docs/SHOWCASE_CHECKPOINT_4.md)

**Checkpoint 3 accepted and frozen on 2026-12-11.** At that checkpoint, verified donor owners issued OTPs and verified recipient owners confirmed simulated pickup exactly once. Donors manage actionable listings in Donations and view completed, expired, cancelled and closed listings in History. A valid donor OTP can return after backgrounding or switching back to the issuing account once the server confirms it is current. Both MySQL schemas reached `0009`, the latest mobile regression passed 124 tests, and all ten final Android retention checks passed. [Roadmap](ROADMAP.md#active-roadmap--direct-pickup-showcase) · [Checkpoint 3 acceptance](docs/SHOWCASE_CHECKPOINT_3.md) · [Checkpoint 2 acceptance](docs/SHOWCASE_CHECKPOINT_2.md)

## Showcase walkthrough

FoodBridge opens on the signed-in organisation's Home. A donor can list food after confirming their location. The listing can include several items, an optional photo and a deadline. One verified recipient organisation reserves the whole donation and confirms pickup with a donor-issued in-app code. Home shows confirmed pickups from committed handovers, with current activity shown separately.

Use Windows PowerShell 5.1, native MySQL and a physical Android 13 phone with SDK 58 Expo Go over USB. The walkthrough covers setup, reserving a multi-item donation, OTP confirmation, screenshot capture and acceptance. [Windows and Android walkthrough](docs/SHOWCASE_CHECKPOINT_5.md) · [Architecture diagrams](docs/ARCHITECTURE.md)

## Android showcase screenshots

| Donor discovery | Recipient browse | Pickup history |
| --- | --- | --- |
| ![Donor map and list of nearby recipient organisations](docs/screenshots/01-donor-discovery.png) | ![Recipient map and nearby available donations](docs/screenshots/02-recipient-browse.png) | ![Recipient pickup history with completed handovers](docs/screenshots/03-pickup-confirmed.png) |

| Donor Home | Recipient Home |
| --- | --- |
| ![Donor Home with confirmed pickups and recent handovers](docs/screenshots/04-donor-home.png) | ![Recipient Home with confirmed pickups and recent handovers](docs/screenshots/05-recipient-home-confirmed.png) |

Each Home screen shows the organisation's own confirmed pickup total.

## Run the mobile app on Windows

Use the SDK 58 version of [Expo Go for Android](https://expo.dev/go?device=true&platform=android&sdkVersion=58) and the USB setup below for sign-in, discovery and pickups. Connect the phone, enable USB debugging and approve the computer on the phone. Keep test accounts, locations and donation details fictional.

Run the initial checks from `mobile/`.

```powershell
npm run typecheck
npm run lint
npm test
```

Run `npm ci` to reproduce the lockfile, `npm install` for approved dependency changes, and `npm run` to list or run project scripts. Use `npx expo install --check` to check compatibility from `mobile/`. The accepted Expo Go build uses the existing pins. [Technical architecture](docs/ARCHITECTURE.md)

### Troubleshoot Node.js and npm on Windows

If PowerShell cannot find the commands, run `Get-Command node,npm,npx` and `nvm list`. Verify NVM's selected Node version, its configured executable or symlink directory, and the current PowerShell PATH. Open a new PowerShell window after correcting the configuration and run `node --version` and `npm --version`.

For Metro troubleshooting with dependencies already installed, this verified Node.js executable is a local fallback. Use the standard npm command for normal startup.

```powershell
$node = 'C:\Users\amitg\AppData\Local\Author Software\nvm\installs\v24.22.3\node.exe'
& $node .\node_modules\expo\bin\cli start --go --localhost --port 8081 --clear
```

## Test the phone-to-backend connection

FoodBridge targets Android 10 (API 29) and newer, with physical Android 13 as the primary test device. Use the SDK 58 Expo Go app. Use the API's health and readiness endpoints to check the connection. Expo reads `EXPO_PUBLIC_API_BASE_URL` at bundle time. Set only the API URL in your mobile environment. Keep database credentials and signing secrets in the backend's ignored root `.env`.

### USB on Windows

USB keeps both development servers on loopback and requires no firewall changes. Enable USB debugging on the phone, attach it by USB, and approve the computer's debugging prompt. From the repo root, start FastAPI in one PowerShell window.

The synthetic Checkpoint 3 handover uses a stable server-side `OTP_SECRET` in the ignored root `.env`. Follow the [OTP provisioning and acceptance runbook](docs/SHOWCASE_CHECKPOINT_3.md#provision-the-otp-secret) after the guarded schema upgrade.

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

In a second PowerShell window at the repo root, start the USB launcher. Install the locked dependencies with `npm --prefix .\mobile ci` once on a fresh checkout.

```powershell
npm --prefix .\mobile run android:usb
```

Keep the launcher running. It uses the locked local Expo CLI, checks Metro on port `8081`, and opens `exp://127.0.0.1:8081` in Expo Go. It restores the API and Metro forwards when the phone reconnects. If it waits for an authorised device, unlock the phone and approve USB debugging. If another project uses port `8081`, stop its Metro terminal first. A FastAPI warning means Expo can open while sign-in and pickups await the backend.

### Trusted private Wi-Fi on Windows

Use this option for connectivity diagnostics. The signed-in walkthrough uses USB. Both devices must be on the same trusted private network, Windows must permit the API and Metro connections, and MySQL must listen only on loopback. The verified local setup has one MySQL TCP listener at `127.0.0.1:3306`. If either MySQL port shows a non-loopback listener, use USB and review the server binding.

```powershell
Get-NetConnectionProfile | Select-Object InterfaceAlias, NetworkCategory
Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias, IPAddress
Get-NetTCPConnection -LocalPort 3306,33060 -State Listen -ErrorAction SilentlyContinue |
    Select-Object LocalAddress, LocalPort
```

From the repo root in a PowerShell window, enter the IPv4 address of the trusted private Wi-Fi interface. Uvicorn binds only to that address.

```powershell
$lanIp = Read-Host 'Laptop IPv4 on the trusted private Wi-Fi network'
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host $lanIp --port 8000 --no-access-log --no-proxy-headers
```

From the repo root in a second PowerShell window, enter the same address and start Expo.

```powershell
$lanIp = Read-Host 'Same laptop IPv4 address'
Set-Location mobile
npm ci
$env:EXPO_PUBLIC_API_BASE_URL = "http://${lanIp}:8000/api/v1"
npm exec -- expo start --go --lan
```

Scan the QR code in Expo Go. If Windows blocks access on this network, use USB with the loopback commands above. For a persistent local setting, put the same `EXPO_PUBLIC_API_BASE_URL` value in the ignored `mobile/.env.local`. Restart Expo and reload the app after changing the URL.

### Verify the local backend

From another PowerShell window, check the API after starting Uvicorn.

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/health'
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/ready'
```

The first request checks the process. The second checks MySQL, authentication configuration and, for the local walkthrough, the schema and pickup-confirmation configuration.

### Standalone Android configuration

The owner confirmed D3 local acceptance on Windows with 740 backend and 143 mobile tests passing. D4 closed on Railway Trial after the private Linux and MySQL checks, public HTTPS, a hosted walkthrough in Expo Go and persistence after an API redeploy. Donors and recipients can register in the hosted portfolio showcase. Recipients need administrator approval before browsing or reserving. The recurring Free transition remains open. [Railway runbook](docs/RAILWAY_DEPLOYMENT.md#d4-acceptance-on-railway-trial)

D5 closed on 2026-12-20. The signed ARM64 APK uses package `com.amitg21.foodbridge`, version name `0.4.0` and Android version code `7`. It uses MapLibre with keyless OpenFreeMap tiles and the hosted Railway HTTPS API. On physical Android 13, the owner confirmed posting, reservation, code-confirmed handover, and one new history entry and confirmed pickup on each account. The [D5 acceptance record](docs/RAILWAY_DEPLOYMENT.md#d5-acceptance-and-local-delivery) lists the APK filename, SHA-256 and installation steps.

The default Expo Go walkthrough uses `react-native-maps`, the loopback API, and fictional data. For a standalone Android build, `FOODBRIDGE_ANDROID_RELEASE=1` selects the tested MapLibre renderer and requires an HTTPS `EXPO_PUBLIC_API_BASE_URL` ending in `/api/v1`. The build generates an unsigned ARM64 APK that can be signed separately with the owner's FoodBridge key. [Windows build from source](docs/ANDROID_APK_HOSTED_PLAN.md#windows-build-from-source)

Gate 0 was verified on 2026-11-29 with Expo Go on a physical Android 13 phone using USB. The phone reported successful connectivity, a stopped backend and recovery after restarting FastAPI. See the [roadmap](ROADMAP.md#phase-0--foundation-week-1) for the regression results.

For a development Android bundle check from `mobile/`, run `npm exec -- expo export --platform android --dev --output-dir dist/android-dev`. For the full backend regression from `backend/` with P0.7 provisioned, run `.\.venv\Scripts\python.exe -m pytest`. The MySQL migration test uses the isolated test schema.

## Test mobile authentication on Android 13

The historical P1.4 baseline used Expo SecureStore `58.0.3`, included in SDK 58 Expo Go. It used Expo `58.0.26` and Expo Router `58.0.32`. The current versions are in the mobile lockfile. The online check recommended Expo `~58.1.0` and Expo Router `~58.0.33`. Those updates were deferred at P1.4. A later native build uses the SecureStore config plugin for Android backup exclusions. Biometric prompts are outside this flow. On Android, SecureStore data is lost when the app is uninstalled or its storage is cleared.

At P1.4, those pins passed all 23 mobile tests, TypeScript, ESLint, and Android development and release bundle exports. The local Expo compatibility manifest accepted all three pins. The targeted scan of 82 repository files and Android bundles found no credential matches. The review session passed 54 focused backend tests and collected 116 tests for the full suite. Windows socket error 10013 blocked its MySQL connection. In local Windows PowerShell, Amit confirmed the full backend regression passed.

On 2026-12-02, Amit confirmed the physical Android 13 acceptance checklist passed. This covered authentication, organisation onboarding, profile retrieval, verification status, SecureStore restoration, logout, protected navigation, and backend outage recovery. The emerald interface carries forward into the showcase. Final visual polish belongs to [Checkpoint 5](ROADMAP.md#active-roadmap--direct-pickup-showcase).

Use synthetic identities over USB. Use the health and readiness endpoints above to check the local connection. Authentication requires HTTPS in release builds and accepts HTTP only for development loopback.

In PowerShell window 1:

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

Attach the phone, enable USB debugging, and authorize the PC. In PowerShell window 2:

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\mobile'
$adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
& $adb devices
& $adb -d reverse tcp:8000 tcp:8000
& $adb -d reverse tcp:8081 tcp:8081
& $adb -d reverse --list
npm ci
$env:EXPO_PUBLIC_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
npm exec -- expo start --go --localhost --port 8081 --clear
```

Open the QR code in SDK 58 Expo Go. If the scanner cannot open it, enter `exp://127.0.0.1:8081` in Expo Go. Keep the USB connection and both PowerShell windows open.

| Android 13 check | Expected behaviour |
|---|---|
| Sign in and register | Create separate donor and recipient accounts with unique `.invalid` emails, fictional display names and demo passwords. Check invalid input, password visibility, then sign in as each role. |
| New and existing organisation | Set up one fictional organisation per account. Confirm a location as each owner. The recipient sees pending verification and the donor can post. Sign out and back in and confirm the existing organisation reappears. Change its name as owner. |
| Verification status | Use the documented synthetic-admin CLI and [verification API](docs/API.md#organisation-onboarding-and-verification). Enter the organisation UUID from the lookup in the admin request. Use a new idempotency key for each intentional decision. Use two recipient organisations. Approve one and reject the other. Refresh the status on the phone. Suspend the approved organisation and refresh again. Check all four labels. |
| Session restoration | Force-close Expo Go using Android app settings and reopen the same FoodBridge project while FastAPI is reachable. Confirm the signed-in home and profile return. Repeat to exercise persistence of the rotated refresh token. |
| Logout and protected routes | Sign out, use Android Back, then force-close and reopen. Confirm signed-out UI and no profile or organisation access from the old navigation history. If testing a deep link, open `exp://127.0.0.1:8081/--/profile` while signed out and confirm it routes to sign-in. |
| Backend outage | Stop FastAPI and retry sign-in or organisation lookup. Check the connection error. Restart FastAPI and retry. Repeat a cold start during an outage to check that an unconfirmed renewal asks for a fresh sign-in. |
| Secure storage | Confirm opening a fresh FoodBridge session brings up sign-in. Confirm the app restores after force-close and remains signed out after logout and reopen. Use a disposable Expo Go install if testing OS-level app-data clearing, since that clears all Expo Go data. |

For admin verification, use the existing `POST /auth/login` and `POST /organisations/{id}/verify` APIs under `http://127.0.0.1:8000/api/v1`. The following PowerShell commands prompt for a synthetic account password and keep tokens in memory. First resolve the recipient organisation ID using its owner account.

```powershell
$api = 'http://127.0.0.1:8000/api/v1'
function Get-DemoTokens([string] $Email) {
    $password = Read-Host "Demo password for $Email" -AsSecureString
    $body = @{
        email = $Email
        password = [System.Net.NetworkCredential]::new('', $password).Password
    } | ConvertTo-Json -Compress
    Invoke-RestMethod -Method Post -Uri "$api/auth/login" -ContentType 'application/json' -Body $body
}

$member = Get-DemoTokens (Read-Host 'Synthetic recipient email')
$membership = Invoke-RestMethod -Uri "$api/users/me/organisation" -Headers @{
    Authorization = "Bearer $($member.access_token)"
}
if ($null -eq $membership) { throw 'Create the synthetic organisation on the phone first.' }
$orgId = $membership.organisation.id
$admin = Get-DemoTokens (Read-Host 'Synthetic administrator email')
$headers = @{
    Authorization = "Bearer $($admin.access_token)"
    'Idempotency-Key' = [guid]::NewGuid().ToString()
}
$snapshot = Invoke-RestMethod -Uri "$api/organisations/$orgId" -Headers @{
    Authorization = $headers.Authorization
}
$decision = @{
    action = 'APPROVE'
    expected_status = $snapshot.verification_status
    expected_version = $snapshot.verification_version
    reason = 'REVIEW_COMPLETED'
} | ConvertTo-Json -Compress
Invoke-RestMethod -Method Post -Uri "$api/organisations/$orgId/verify" -Headers $headers `
    -ContentType 'application/json' -Body $decision | Select-Object verification_status, verification_version
Remove-Variable member, admin, headers, membership, snapshot
```

For rejection use `REJECT` when the profile is `PENDING`. For suspension use `SUSPEND` when it is `VERIFIED`. Read a fresh profile for each intentional decision. For a network retry of the same submitted decision, keep its original body and idempotency key. Share only verification states, HTTP status codes and test outcomes.

From `backend/` in local PowerShell, run the full regression against the existing isolated test schema. The suite covers organisation lookup and the revision `0004` verification precondition. See the [revision 0004 setup](#verification-version-migration-0004) before running it.

```powershell
.\.venv\Scripts\python.exe -m pytest -x --tb=short
```

### Phase 1 verified baseline

Amit confirmed **126 backend tests passed in 5.47 seconds** on Windows. The dedicated migration account applied revision `0004` to development. The final read-only review confirmed that `foodbridge_dev` and `foodbridge_test` report `0004 (head)` and that the application account has only schema-scoped data privileges. Live health and readiness each returned HTTP 200. Ruff lint and formatting and `pip check` passed.

After the targeted `cross-spawn` 7.1.2 update, the Windows review passed **28 mobile tests**, TypeScript, ESLint, Expo CLI and Metro startup, Android fingerprint generation, and Android development and release bundle exports. The credential scan found zero matches across 145 repository and export files. Both npm audits reported zero critical, zero high and three moderate package entries. The offline Expo compatibility check accepted the pins. Online validation remains unverified.

**Phase 1 and Gate 1 were accepted on 2026-12-03.** Amit confirmed the full run on Windows PowerShell `5.1.26100.9818` and a physical Android 13 phone. Synthetic donor and recipient onboarding, administrator approvals, stale decision and idempotent replay checks, organisation isolation, session restoration, logout, protected navigation and outage recovery passed. See the [Gate 1 acceptance record](docs/GATE_1_ACCEPTANCE.md#accepted-result-2026-12-03).

This baseline is for the local showcase. Public deployment would require compatible upstream remediation of the [remaining tooling advisories](docs/DECISIONS.md#p15-security-maintenance) and a renewed security assessment.

### P2.1 supply and demand database

Revision `0005` introduces donations, donor declarations and recipient requests. See the [database contract](docs/DATABASE.md#revision-0005-supply-and-demand), [validation and audit contracts](docs/API.md#supply-and-demand-input-contracts), and [Windows PowerShell 5.1 verification and development runbook](docs/P2_1_DEVELOPMENT_MIGRATION.md).

**P2.1 accepted on 2026-12-05.** The user-confirmed Windows run passed 325 backend tests in 7.27 seconds and 28 mobile tests. TypeScript, ESLint, Ruff lint and formatting, `pip check` and the Alembic schema check passed. Both MySQL schemas reached `0005` using their existing restricted accounts. The development migration preserved all 66 Phase 1 records, with matching counts and checksums across seven tables. Post-migration health and readiness both returned HTTP 200 with `{"status":"ok"}`. All six physical Android 13 smoke checks passed. The backup ACL review and saved SHA-256 comparison passed. Backup restorability remains untested. [Accepted migration results](docs/P2_1_DEVELOPMENT_MIGRATION.md#accepted-result-2026-12-05)

The P2.1 regression cycled the dedicated disposable test schema through revisions up to `0005` and read development for runtime-account and readiness checks. For current migration notes, see the [database contract](docs/DATABASE.md#revision-0007-listing-kind).

### P2.2 donation management APIs

**P2.2 accepted on 2026-12-05.** The user-executed Windows regression passed 420 backend tests in 12.12 seconds, including 45 donation contract tests and 50 donation MySQL integration tests. The disposable test database was at Alembic `0005 (head)`, and the schema comparison found no new upgrade operations. Ruff lint and formatting, `pip check`, TypeScript, ESLint and all 28 mobile tests passed. Live health and readiness returned HTTP 200 with status `ok`. The synthetic donation smoke test passed scoped reads and privacy, attestation and no-op edits, cancellation, and exact receipt replay. [Acceptance results](docs/P2_2_DONATION_ACCEPTANCE.md#accepted-result-2026-12-05)

The five donation endpoints cover creation, listing, detail, editing and cancellation. P2.2 uses the existing schema, privileges and dependency pins. [Donation API contract](docs/API.md#donation-management)

### P2.3 recipient request management APIs

**P2.3 accepted on 2026-12-06.** The user confirmed that the full local backend and mobile regressions and Alembic checks passed. The reviewed suite contains 600 backend cases and 28 mobile cases. The live loopback smoke test passed all four check groups, including health and readiness, scoped reads and numeric distance, transactional location changes, slot reuse and exact receipt replay. All three synthetic requests finished cancelled with their history retained. [Acceptance results](docs/P2_3_REQUEST_ACCEPTANCE.md#accepted-result-2026-12-06)

The five recipient request endpoints remain for compatibility. Elapsed OPEN requests retain their slot until a lifecycle transition. P2.5, request-driven rematching and Gate 2 belong to the historical roadmap. [Recipient request API contract](docs/API.md#recipient-request-management)

### P2.4a owned location discovery

**P2.4a accepted on 2026-12-06.** The user-run native Windows regression passed 644 backend tests in 19.54 seconds, including 44 new location tests. The mobile baseline is 28 passing tests. The disposable MySQL schema remains at `0005 (head)`, and Alembic found no new upgrade operations. All three live loopback smoke groups passed. [Acceptance results](docs/P2_4A_LOCATION_ACCEPTANCE.md#accepted-result-2026-12-06)

The backend lists location IDs and labels for the signed-in member's own organisation. [Location API contract](docs/API.md#owned-location-discovery)

### P2.4b mobile foundations

**P2.4b accepted on 2026-12-07.** The mobile foundations add typed donation, recipient request and owned location clients, session-scoped query state, form validation and mutation recovery. The production operation-key generator passed in Expo Go on a physical Android 13 phone. All 75 mobile tests, TypeScript, ESLint and the Android bundle export passed. The accepted backend baseline is 644 tests and Alembic `0005`. [Acceptance results](docs/P2_4B_MOBILE_FOUNDATIONS.md#accepted-result-2026-12-07)

### P2.4c and P2.4d mobile workflows

These request-driven workflows established role-scoped screens, owned location selection and mutation recovery. P2.4e physical acceptance was superseded before completion. The active donor tabs are Donations, History and Profile. Recipient tabs are Browse, Pickups and Profile. Recipient request management is outside the active mobile experience. [Historical P2.4 runbook](docs/P2_4_MOBILE_ACCEPTANCE.md) · [Current Android runbook](docs/SHOWCASE_CHECKPOINT_2.md#physical-android-13-acceptance)

### Verification version migration 0004

If a fresh disposable test schema has no `organisations` table, first run `python -m alembic -x target=test upgrade 0003` from `backend/` in the project virtual environment. Review `SHOW GRANTS` for the existing dedicated accounts. If `ALTER` is missing, the DBA can use the following table-scoped grant on the two existing `organisations` tables. Use the test grant before the disposable-schema checks. Use the development grant only after reviewing the migration and approving the development upgrade. These exact table scopes use literal underscores. The existing schema grants already provide `CREATE` and `INSERT`.

```sql
GRANT ALTER ON `foodbridge_test`.`organisations` TO 'foodbridge_test'@'127.0.0.1';
GRANT ALTER ON `foodbridge_dev`.`organisations` TO 'foodbridge_migrate'@'127.0.0.1';
```

For a verified `0003` to `0004` development upgrade, back up the development schema and stop the API. Use the dedicated migration account procedure below, verify that `alembic current` reports `0003`, run `alembic upgrade 0004`, and verify the new revision. Restart the API with its runtime account.

## Run the backend on Windows

From the repository root in PowerShell, verify the Python version, create an isolated environment, and start FastAPI. This setup was tested on CPython 3.14.6. The venv executable can be used directly from PowerShell.

```powershell
cd backend
py -3.14 --version
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

In a second PowerShell window, run the liveness check. Expect HTTP 200 and `{"status":"ok"}`. The health endpoint works without MySQL connectivity, a `.env` file, DB credentials, or JWT and OTP secrets.

```powershell
curl.exe -i http://127.0.0.1:8000/api/v1/health
```

Run the backend checks from `backend/`.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -m "not mysql"
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

### Configure local authentication

From the repository root, verify Git ignores `.env` and that the existing MySQL credentials are configured. From `backend/`, install the pinned dependencies and generate the JWT signing secret. This command adds a secret only if the existing entry is empty and does not print the secret. Preserve a separate signing key for each environment.

```powershell
git check-ignore .env
Set-Location backend
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-dev.txt
@'
from pathlib import Path
from secrets import token_urlsafe

from dotenv import dotenv_values, set_key

path = Path("../.env")
if not path.is_file():
    raise SystemExit("Configure the root .env before generating a signing secret.")
if dotenv_values(path, interpolate=False, encoding="utf-8-sig").get("JWT_SECRET"):
    print("JWT_SECRET is already set and was kept.")
else:
    set_key(path, "JWT_SECRET", token_urlsafe(32), quote_mode="never", encoding="utf-8-sig")
    print("JWT_SECRET was written to the ignored root .env.")
'@ | .\.venv\Scripts\python.exe -
```

Restart Uvicorn after configuring the secret. `JWT_ALGORITHM` supports only `HS256`. The defaults are 15 minutes for access and seven days from login for the refresh family. Both can be shortened. Replacing the signing key invalidates previously issued access tokens. Refresh families continue to use their database expiry and revocation state.

Test auth with synthetic accounts over local loopback or USB forwarding. The Wi-Fi launch option is useful for the connection panel. Use HTTPS for authentication outside the loopback development setup. With valid database and auth settings, `/api/v1/health` and `/api/v1/ready` return 200. With missing or invalid auth configuration, liveness stays 200 and readiness returns 503. See the [authentication contract](docs/API.md#authentication) for routes and errors.

The 2026-12-01 local verification used Windows and CPython 3.14.6. All 88 backend tests passed in 3.30 seconds, including the 40 MySQL integration tests. The pinned auth packages installed from binary wheels, `pip check` passed, and live liveness and readiness each returned HTTP 200 with `{"status":"ok"}`. The test schema finished at revision `0002`. P1.2 requires no database migration.

### Provision a synthetic administrator

After applying revision `0003`, run this from `backend/` in an interactive PowerShell terminal with the regular development app settings. Enter and confirm a new password privately at the non-echoing prompts. Use a fictional address under a `.invalid` domain and a unique synthetic name.

```powershell
.\.venv\Scripts\python.exe -m app.cli.create_admin --email admin@example.invalid --display-name 'Synthetic Admin'
```

The tool requires the loopback `foodbridge_dev` schema and authenticated `foodbridge_app@127.0.0.1` account. It creates a new ADMIN and a sanitized audit event in one transaction. An existing email returns a conflict without changing that account. Sign in with the usual authentication endpoint, then use the [organisation verification contract](docs/API.md#organisation-onboarding-and-verification). The CLI output contains the created account's UUID.

The 2026-12-02 local Windows verification passed all 115 backend tests. Both schemas reported Alembic `0003 (head)`, and the development upgrade used the dedicated `foodbridge_migrate` account. Live health and readiness each returned HTTP 200. The separate review session passed 54 focused tests, Ruff lint and formatting, and `pip check`. It rendered the upgrade and disposable-test downgrade SQL offline. Windows socket error 10013 prevented that session from querying the live MySQL schemas.

### Configure local MySQL for P0.7

#### Verified loopback-only configuration

The `MySQL2610` service reads `C:\ProgramData\MySQL\MySQL Server 26.10\my.ini`. The local configuration uses these values under the existing `[mysqld]` section.

```ini
bind-address=127.0.0.1
mysqlx=OFF
```

After the service restart, the only MySQL TCP listener was `127.0.0.1:3306`. Port `33060` had no listener. Both dedicated FoodBridge accounts authenticated, both schemas were at Alembic `0001 (head)`, all 17 backend tests passed, and live `/api/v1/health` and `/api/v1/ready` returned HTTP 200. Run the listener check in the [Windows device-testing instructions](#trusted-private-wi-fi-on-windows) to confirm the current bindings. Keep the option file and its backups outside the repository.

#### Provision dedicated local accounts

Use the existing `MySQL2610` service on `127.0.0.1:3306`. Open its MySQL client from PowerShell and enter your admin password at its local prompt.

```powershell
& 'C:\Program Files\MySQL\MySQL Server 26.10\bin\mysql.exe' --protocol=TCP --host=127.0.0.1 --port=3306 --user=root --password
```

In MySQL, check whether the proposed names are available. If any proposed schema or account already exists, stop and verify that it belongs to FoodBridge before changing it.

```sql
SELECT VERSION(), @@GLOBAL.partial_revokes, @@default_storage_engine;
SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA
WHERE SCHEMA_NAME IN ('foodbridge_dev', 'foodbridge_test');
SELECT User, Host FROM mysql.user
WHERE User IN ('foodbridge_app', 'foodbridge_migrate', 'foodbridge_test');
```

Create the two dedicated schemas and the three loopback-only accounts. MySQL returns the generated passwords on screen. Save them privately for the next steps.

```sql
CREATE DATABASE foodbridge_dev CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE foodbridge_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'foodbridge_app'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY RANDOM PASSWORD;
CREATE USER 'foodbridge_migrate'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY RANDOM PASSWORD;
CREATE USER 'foodbridge_test'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY RANDOM PASSWORD;
```

With `partial_revokes` off (`0`), use the grants below. With it on (`1`), omit the backslash before each underscore in the three `ON` clauses. The runtime account gets data privileges only. Revisions `0002` and `0003` use `CREATE` and `REFERENCES` for their tables with inline keys and foreign keys. The disposable test schema also needs `DROP` for downgrade verification. A working P1.1 setup already has these grants.

```sql
GRANT SELECT, INSERT, UPDATE, DELETE ON `foodbridge\_dev`.* TO 'foodbridge_app'@'127.0.0.1';
GRANT CREATE, REFERENCES, SELECT, INSERT, UPDATE, DELETE ON `foodbridge\_dev`.* TO 'foodbridge_migrate'@'127.0.0.1';
GRANT CREATE, REFERENCES, DROP, SELECT, INSERT, UPDATE, DELETE ON `foodbridge\_test`.* TO 'foodbridge_test'@'127.0.0.1';
EXIT;
```

From the repository root, create `.env` if you do not already have one and open it locally.

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
notepad.exe .env
```

Keep the `DB_NAME=foodbridge_dev`, `DB_USER=foodbridge_app`, `TEST_DB_NAME=foodbridge_test`, and `TEST_DB_USER=foodbridge_test` values from the template. Fill `DB_PASSWORD` and `TEST_DB_PASSWORD` with the corresponding generated passwords. Keep `.env` private. To preserve punctuation, enclose values in single quotes and escape any literal single quote or backslash with a backslash. If a password contains `${...}`, set that password through its process environment variable to preserve it literally. Leave JWT and OTP secrets blank for P0.7.

For an existing P0.7 setup, inspect `SHOW GRANTS` for the three accounts. Grant only the missing privileges on their respective schema scopes. With `partial_revokes=0`, use escaped underscores for exact scope. If an existing scope has a wildcard underscore, add the grants on the escaped scope and revoke the old wildcard grant. Verify runtime has no schema-changing privileges and `SHOW COLLATION WHERE Collation = 'utf8mb4_0900_bin'` returns one row before upgrading.

From `backend/`, run the regression suite against the dedicated, disposable `foodbridge_test` schema. It queries development with read-only SQL. The migration tests cycle the test schema through `0001`, `0002`, `0003`, `0004`, `0005`, and an empty state. They refuse to clear a schema containing unrelated tables, application records or a table set that disagrees with its revision. Keep the test schema exclusively for these checks and take other processes off it during the run.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -x --tb=short
.\.venv\Scripts\python.exe -m alembic -x target=test current --check-heads
```

The block below documents the historical P1.3 development upgrade from `0002` to `0003`. For revision `0005`, use the separate runbook after explicit development approval. The guard verifies the local host, port, schema and authenticated account before Alembic runs. Start the API separately with the runtime credentials in `.env`.

```powershell
$previousDbUser = $env:DB_USER
$previousDbPassword = $env:DB_PASSWORD
try {
    $env:DB_USER = 'foodbridge_migrate'
    $env:DB_PASSWORD = Read-Host 'FoodBridge migration account password' -MaskInput
    $current = .\.venv\Scripts\python.exe -m alembic current
    if ($LASTEXITCODE -ne 0 -or ($current -join ' ').Trim() -cne '0002') {
        throw 'The historical P1.3 procedure requires development revision 0002.'
    }
    .\.venv\Scripts\python.exe -m alembic upgrade 0003
    if ($LASTEXITCODE -ne 0) { throw 'Upgrade failed. Follow the migration recovery notes before retrying.' }
    .\.venv\Scripts\python.exe -m alembic current
    if ($LASTEXITCODE -ne 0) { throw 'Could not verify the development revision.' }
} finally {
    $env:DB_USER = $previousDbUser
    $env:DB_PASSWORD = $previousDbPassword
}
```

For that historical P1.3 upgrade from P1.2, expect `0002` before the upgrade and `0003` afterward. The accepted showcase development baseline is `0008`. [Checkpoint 2 migration and acceptance record](docs/SHOWCASE_CHECKPOINT_2.md#accepted-development-migration)

Restart Uvicorn after editing `.env`. With valid auth settings and MySQL reachable, both commands return HTTP 200 and `{"status":"ok"}`. When MySQL or authentication configuration is unavailable, `/ready` returns a generic 503 and `/health` still returns 200.

```powershell
curl.exe -i http://127.0.0.1:8000/api/v1/health
curl.exe -i http://127.0.0.1:8000/api/v1/ready
```

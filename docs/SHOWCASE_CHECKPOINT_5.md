# Checkpoint 5 - final showcase release

**Accepted source release `v0.4.0`.** PR #3 merged into `main` at `d6ccd03`. The local Android 13 acceptance covers multi-item whole donations, exclusive reservations, OTP confirmation and the Stitch redesign using MySQL revision `0013` and Expo Go SDK 58. The Railway backend and standalone APK have a separate acceptance plan. [GitHub release](https://github.com/amitg21/FoodBridge/releases/tag/v0.4.0) · [Hosted Android plan](ANDROID_APK_HOSTED_PLAN.md)

## Release hardening

This pass covers signup and sessions (row 2), location and discovery (rows 4, 8–11 and 13–14), private pickup and OTP (rows 15–19), legacy history (rows 6 and 21), and final acceptance (rows 34 and 36). [Approved requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

- Fresh reservations require an eligible real pickup and the recipient's current nearby scope. Moving a location preserves earlier published pickup destinations and valid handover codes. A donor who has never needed approval can retain a valid handover code after an app refresh.
- An owner can remove a photo after booking. Location search centres the map without saving the first result, and the location editor preserves the recipient's coarse sharing preference.
- The active router omits old recipient request and saved-location management routes. Historical data and earlier acceptance records remain available for maintenance. A background task persists due expirations and removes expired session metadata and replay keys in bounded batches.
- The Android launcher uses the FoodBridge identity. Standalone Android configuration requires an HTTPS API and a restricted maps key. The Expo Go walkthrough uses the loopback backend.

The release-hardening regression passed 721 backend and 140 mobile tests. Ruff, TypeScript, ESLint, Android bundle export and Android project fingerprint generation passed. The Expo online compatibility check passed after aligning six packages with the SDK 58 recommendations. Both npm audits reported zero advisories. The isolated MySQL schema remains at `0013` with no Alembic differences.

On 2026-12-16, FoodBridge loaded Donor Home and the saved Location screen on Android 13 using Expo Go and USB. The handset refused automated touch input, so these screens were verified with device inspection and taps performed by hand.

The same local runtime passed an API walkthrough with a fictional donor with no approval and a newly approved fictional recipient. It covered nearby discovery, a whole-donation reservation, a donor pin change with the original destination and live code preserved, removal of a photo after booking, OTP completion, one completed pickup on each Home summary, and removal of the exact pickup location from the completed reservation.

On 2026-12-16, Amit confirmed the Android checks passed for map search and pin selection, preserving approximate-area sharing when renaming a location, posting and reserving a multi-item donation, photo viewing and removal after booking, directions to the original pin, OTP retention and completion after a location change, Home counts, history and completed-pickup privacy.

The subsequent donor status correction covers matrix rows **3–4, 8, 10–11 and 26**. Regression tests cover donor presentation across Home, Profile, Manage organisation and Location, donor moderation, and recipient-only admin review. The consolidated runs passed 721 backend and 135 mobile tests. The disposable schema stayed at `0013` with no Alembic differences. The final walkthrough above remains the physical acceptance record. A public deployment remains outside this acceptance.

## Stitch Android acceptance

Windows checks passed 716 backend tests (including the disposable MySQL upgrade and active-pickup contact restrictions), 138 mobile tests, Ruff, TypeScript, ESLint and Android bundle export. The disposable schema was at `0013` with a clean Alembic comparison. The backend suite emitted 24 warnings from the existing SQLAlchemy `Result.tuples()` call. Development was verified at `0012` during that run.

The inline primary-location update passed 717 backend tests, 139 mobile tests, Ruff, TypeScript, ESLint and Android bundle export. The development and disposable schemas both report `0013`. Amit confirmed the on-device primary-location check passed, including the saved map preview, inline pin change and separate Pickup locations tile.

On 2026-12-15, Amit confirmed the final Android walkthrough passed. It covered the standard Post food form reached from Discover, a verified recipient finding and reserving the donation, enabling and revoking pickup phone sharing, OTP completion, both Home counts, the completed handover in history and removal of private directions after completion. Five portfolio screenshots are linked in the README.

The primary-location-only update passed 718 backend tests, 140 mobile tests, Ruff, TypeScript, ESLint and Android bundle export. The disposable schema remains at `0013` with no schema differences. On the phone, donor Profile showed one location entry and Post Food displayed the configured pickup location without a chooser. Amit confirmed in Expo Go that the renamed **Location** screen and the saved pickup location in Post Food worked. Native MySQL tests confirmed that a pin change preserves the existing reservation destination. The later Android checks above cover the same scenario.

Prepare the development schema with the backup and upgrade commands below. Start Uvicorn and Metro using the Windows and Android setup section. Use fictional accounts, food and phone numbers.

1. Sign in as donor, verified recipient and administrator. Compare the screen hierarchy and role tabs with the Stitch export, then check Android Back and large text. Confirm a pending recipient can view status and location while Browse stays locked. Check that the donor can use their confirmed location without seeing an approval prompt or verification badge.
2. From donor Home, open Discover and tap **Post food** on a recipient card. Confirm the standard posting form opens and shows the donor's saved location for pickup. Check both the live map and nearby list. Publish a multi-item donation and reserve it from a verified recipient's Browse screen.
3. On Profile, edit the contact card and save. Confirm the name, phone and email persist after leaving and returning. Open **Location** and check the saved name and map pin. Tap **Change location** and confirm that the preview updates after saving. Check that the existing reservation still uses its original destination. With sharing off, confirm the pickup partner has no call action. Enable sharing, refresh the partner's active pickup and open the dialer without placing a call. Switch sharing off and confirm the action goes away on refresh.
4. Issue and submit the six-digit code. Check the donor and recipient Home counts, recent handovers and terminal history. Confirm the call action and private directions disappear. Check the loading/error recovery when the app is offline.

## Donor posting and photo acceptance

Revision `0012` adds a nullable photo column. Install the locked runtime and mobile dependencies, rehearse the upgrade in the disposable schema, then upgrade the development schema using the dedicated migration account and verified backup procedure below. Use `upgrade head`, `current --check-heads`, and `check` against the selected schema.

Windows verification passed 715 backend tests, including native MySQL migration, donor posting with a photo, recipient access and OTP confirmation. The disposable schema is at `0012` with a clean Alembic comparison. The suite reported 21 existing SQLAlchemy `Result.tuples()` warnings. All 138 mobile tests, TypeScript, ESLint and Android bundle export passed.

On 2026-12-15, Amit confirmed that the Android walkthrough worked. A fresh donor posted with a photo before admin approval, an approved recipient viewed the photo and reserved the donation, and the donor's six-digit code confirmed pickup. Posting without a photo also worked. A read-only MySQL check confirmed that the development schema is at `0012`.

### Prepare the development schema for Android

Stop Uvicorn and leave MySQL running. Paste the entire block into an interactive PowerShell window. It uses the existing private `FoodBridgeBackups` directory. Type the local `foodbridge_migrate` password at both prompts. The MySQL prompt hides your typing. If it reports `using password: NO`, the client received no password. The block stops if the dump fails or the file is empty, before it hashes the backup or runs Alembic.

```powershell
& {
    Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend' -ErrorAction Stop
    $python = '.\.venv\Scripts\python.exe'
    $dumpTool = 'C:\Program Files\MySQL\MySQL Server 26.10\bin\mysqldump.exe'
    $backupRoot = Get-Item -LiteralPath 'C:\Users\amitg\FoodBridgeBackups' -ErrorAction Stop
    $backupFile = Join-Path $backupRoot.FullName ('foodbridge-dev-before-0013-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '.sql')

    & $dumpTool --no-defaults --no-login-paths --protocol=TCP --host=127.0.0.1 --port=3306 `
        --user=foodbridge_migrate --password --single-transaction --quick --no-tablespaces `
        --set-gtid-purged=OFF --skip-triggers --skip-masking-policies --skip-column-statistics `
        --hex-blob "--result-file=$backupFile" foodbridge_dev
    if ($LASTEXITCODE -ne 0) { throw 'Backup command failed. Migration stopped.' }
    if ((Get-Item -LiteralPath $backupFile -ErrorAction Stop).Length -eq 0) {
        throw 'Backup file is empty. Migration stopped.'
    }
    Get-FileHash -Algorithm SHA256 -LiteralPath $backupFile -ErrorAction Stop

    $previousDbUser = $env:DB_USER
    $previousDbPassword = $env:DB_PASSWORD
    $migrationPassword = Read-Host 'Enter the same foodbridge_migrate password' -AsSecureString
    try {
        if ($migrationPassword.Length -eq 0) { throw 'Password is empty. Migration stopped.' }
        $env:DB_USER = 'foodbridge_migrate'
        $env:DB_PASSWORD = [Net.NetworkCredential]::new('', $migrationPassword).Password
        & $python -m alembic -x target=app upgrade 0013
        if ($LASTEXITCODE -ne 0) { throw 'Development migration failed.' }
        & $python -m alembic -x target=app current --check-heads
        if ($LASTEXITCODE -ne 0) { throw 'Development migration head check failed.' }
        & $python -m alembic -x target=app check
        if ($LASTEXITCODE -ne 0) { throw 'Development schema comparison failed.' }
    } finally {
        $env:DB_USER = $previousDbUser
        $env:DB_PASSWORD = $previousDbPassword
        $migrationPassword.Dispose()
    }
}
```

Restart Uvicorn in demo mode and use `npm --prefix 'C:\Users\amitg\Projects\FoodBridge\mobile' run android:usb` from a separate window.

On Android, use a fresh fictional donor account. Create a donor profile, confirm a pickup location and post a multi-item donation with a fictional food photo before any admin action. A pending recipient should have restricted Browse and reservation access. Approve the recipient and check that Browse details display the photo and the active pickup alone shows the frozen destination. Generate and confirm the pickup code. Finally check that **Post food** also succeeds with the photo omitted.

## Initial whole-donation verification (historical)

The managed workspace passed 419 non-MySQL backend tests and 131 mobile tests. Ruff, `pip check`, TypeScript, ESLint and an Android bundle export passed. Alembic reports `0011` as head and the offline upgrade SQL adds the exclusive reservation key without deleting records. An isolated SQL smoke test exercised item creation, the all-items category rule, exclusivity, cancellation and rebooking, private pickup details, OTP replay and confirmed Home counts. Native MySQL timed out at `127.0.0.1:3306` before the migration and concurrency tests could start. Development migration and physical Android acceptance remain pending.

## Historical evidence before whole donations

| Check | Result |
| --- | --- |
| Consolidated mobile regression | Amit ran `npm ci` and the full mobile suite on native Windows with Node `24.22.3` and npm `11.19.1`. All 128 tests, TypeScript and ESLint passed. npm reported three moderate advisories and an ESLint version-support warning during installation. |
| Expo and Android bundle | The offline SDK manifest check reported dependencies up to date. The Android development bundle exported successfully. Native online Expo validation reported six compatibility recommendations, deferred under the existing pinned baseline. |
| Focused backend checks | 49 passed. Ruff lint and format and `pip check` passed. The in-memory SQL smoke check verified the 3/7 split, organisation scope, deadlines and the Home OpenAPI contract. |
| Consolidated native backend regression | Amit ran the original candidate on native Windows. All 703 tests passed in 30.53 seconds, including MySQL integration. Ruff lint and format and `pip check` passed. Before the real-discovery update, the revised suite passed all 707 tests in 34.73 seconds. Both runs reported 22 existing SQLAlchemy `Result.tuples()` deprecation warnings. |
| Disposable MySQL schema | `0010 (head)` before and after the native run. Alembic reported no new upgrade operations. |
| Development MySQL schema | Checkpoint 5 head and schema comparison pending. |
| Live Home API after handovers | On 2026-12-12, the donor returned 10 completed servings and 2 confirmed pickups. Recipient A returned 3 and 1, and recipient B returned 7 and 1. All three returned zero active pickups. The donor's scoped listing API attributed all 10 completed servings to the single synthetic listing `Fictional Stew`. Direct MySQL reconciliation remains pending. |
| Physical Android and screenshots | Amit reported that the walkthrough worked. During the walkthrough the donor encountered an unavailable handover service because the workspace was missing `OTP_SECRET`. The local setting was provisioned and validated, and subsequent Home API reads showed both handovers complete. Final screenshots and retesting the refinements below remain pending. |

Native Expo validation recommended `expo` `~58.1.3`, `expo-router` `~58.1.0`, `expo-secure-store` `~58.0.4`, `expo-status-bar` `~58.0.6`, `react-native` `0.88.2` and `react-native-screens` `~4.31.0`. Answer `n` at the fix prompt for this acceptance run. Any dependency update is a separate decision.

## Initial walkthrough refinements (historical)

This record predates recipient-only verification and whole-donation acceptance. Use the current walkthrough and regression results for the final scope.

- Donor and recipient registration and the local administrator CLI accept 8–128 characters. On Android, check that eight characters register successfully and seven show the minimum-length error. The CLI continues to create the administrator account privately.
- On Android, submit a fictional organisation’s primary location as its owner. Sign in as the administrator, open the verification requests on Home, and approve the organisation. Confirm the request leaves the queue and the owner sees **Verified** after refreshing. Donor and recipient accounts are denied access to the queue API.
- Browse and donation details group the serving count, meal type and pickup deadline. Browse shows the donor and coarse area. Donor details retain the serving balances and pickup actions. Synthetic details omit the food-safety placeholder.
- Search for a public city or area such as `Bhopal`. The first result appears on the map, and other matches appear as selectable markers. Tap or drag to refine the pin, then select **Confirm location**. A recipient who enables approximate area sharing can appear in donor discovery. A donor listing uses its pickup pin in recipient Browse. Both screens show the results list below the map. Confirm nearby results, distant exclusion, and the frozen private pin on the assigned recipient's active pickup. Use fictional organisations and meals for the release evidence.

The initial picker refinements passed 53 focused backend tests, 129 mobile tests and Android development bundle export. The managed environment could neither reach the local MySQL listener nor resolve the Photon host.

After adding administrator review, 70 focused backend tests, 130 mobile tests, TypeScript, ESLint and the Android development bundle passed. An isolated SQL check verified queue filtering, pagination, coarse data and the admin role check. The native MySQL approval checks timed out in the managed environment during connection setup.

Native API verification on 2026-12-13 returned `401` for a signed-out verification queue request and `403` for a signed-in donor's request. Amit confirmed that the approved donor request left the administrator's queue on Android and that the donor saw **Verified** after signing back in and refreshing Home.

The initial real-discovery update used the existing `0010` schema and package lockfile. All 418 non-MySQL backend tests and 131 mobile tests passed. Ruff, `pip check`, TypeScript, ESLint and Android development bundle export passed. The revised backend suite collected 709 tests. The new native MySQL test for both discovery feeds and the frozen pickup snapshot could not start because the local listener was unreachable from the managed environment. Amit confirmed that real discovery worked on the phone. No separate test log was supplied with that confirmation.

The simplified picker and discovery screens use the same schema and dependency lockfile. The 418 non-MySQL backend tests and 132 mobile tests passed. The revised MySQL cases cover retaining verified status, rejecting a stale review version, refreshing nearby discovery and keeping active pickup directions. Native MySQL could not start those cases because the workspace connection to `127.0.0.1:3306` timed out. The updated Android walkthrough remains pending.

## Windows and Android setup

Use native Windows PowerShell 5.1, Node 24, Python 3.14, native MySQL on `127.0.0.1:3306`, and Android SDK platform-tools. Use Android 13 and the SDK 58 version of Expo Go. From the repository root, install the pinned dependencies in their own directories.

```powershell
Push-Location backend
try {
    if (-not (Test-Path '.\.venv\Scripts\python.exe')) { py -3.14 -m venv .venv }
    .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
    if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed.' }
} finally { Pop-Location }

Push-Location mobile
try {
    npm ci
    if ($LASTEXITCODE -ne 0) { throw 'Locked mobile dependency installation failed.' }
} finally { Pop-Location }
```

Use `.env.example` to configure an ignored root `.env`. Use the dedicated runtime and test accounts and generate the separate JWT and OTP secrets into `.env`. Upgrade both schemas to `0013` before starting the updated backend. [MySQL account setup](../README.md#provision-dedicated-local-accounts) · [JWT setup](../README.md#configure-local-authentication) · [OTP setup](SHOWCASE_CHECKPOINT_3.md#provision-the-otp-secret)

For a fresh pair of empty schemas, use the dedicated Alembic accounts and build the schema in revision order. The app target uses the migration account supplied in the PowerShell process. The test target uses the `TEST_DB_*` settings in `.env`. In the table below, apply the listed `ALTER` grant to the newly available table in each schema, for that schema’s migration or test account, before continuing. The runtime account retains its data-only grants. For existing data and earlier revisions, follow the corresponding guarded migration records. [Alembic target guards](../backend/alembic/env.py) · [Checkpoint 4 migration record](SHOWCASE_CHECKPOINT_4.md#stage-1---disposable-mysql-and-revision-0010)

| Upgrade empty schemas through | Grant `ALTER` on the named table before the next upgrade |
| --- | --- |
| `0002` | `organisations` and `locations` |
| `0005` | `donations` |
| `0008` | `reservations` |
| `0013` | Confirm the revision and clean schema with `current --check-heads` and `check`. |

From `backend/`, a test upgrade command is `.\.venv\Scripts\python.exe -m alembic -x target=test upgrade 0002`. For development, use the PowerShell 5.1 block below with the account and revision appropriate to the current empty-schema bootstrap step.

```powershell
$previousDbUser = $env:DB_USER
$previousDbPassword = $env:DB_PASSWORD
try {
    $migrationPassword = Read-Host 'FoodBridge migration account password' -AsSecureString
    $env:DB_USER = 'foodbridge_migrate'
    $env:DB_PASSWORD = [System.Net.NetworkCredential]::new('', $migrationPassword).Password
    .\.venv\Scripts\python.exe -m alembic upgrade 0002
    if ($LASTEXITCODE) { throw 'The development bootstrap step failed.' }
} finally {
    $env:DB_USER = $previousDbUser
    $env:DB_PASSWORD = $previousDbPassword
}
```

### Upgrade existing schemas to 0011

Close backend writers during the upgrade. Use the existing table-scoped `ALTER` grants on `donations` and `reservations`. Rehearse against the disposable schema first. From `backend/` run `.\.venv\Scripts\python.exe -m alembic -x target=test upgrade 0011`, then `current --check-heads` and `check` for that target. Review native migration and reservation tests before upgrading development. For development, use the protected backup, SHA-256 verification and existing dedicated migration account procedure, capture pre-upgrade row counts, and change the guarded command above to `upgrade 0011`. Compare the original column data and counts, including reservations and pickup snapshots, and run `current --check-heads` and `check` before restarting writers. A partial DDL upgrade requires inspection before retrying. [Protected backup procedure](SHOWCASE_CHECKPOINT_4.md)

Start Uvicorn under the runtime account after the schemas have been prepared.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$env:FOODBRIDGE_DEMO_MODE = 'true'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

Confirm `GET /api/v1/health` and `GET /api/v1/ready` both return `200` at `http://127.0.0.1:8000`. In another PowerShell window, attach the phone, authorise USB debugging and start the USB launcher.

```powershell
npm --prefix 'C:\Users\amitg\Projects\FoodBridge\mobile' run android:usb
```

Keep the launcher open while testing. It opens `exp://127.0.0.1:8081` in Expo Go and restores the USB forwards after reconnecting. Use fresh fictional organisations for zero starting totals. Keep the phone's API access on USB and use the local backend for all demo writes.

## Android 13 walkthrough

1. Register one donor owner and two recipient owners using fictional details. Sign in to each and confirm Home opens without a prior session's data. From Home, open Manage organisation, create the fictional organisation and use **Confirm location** to set a primary pin near the same public place for all three. Opt in to approximate area sharing on both recipients. Use a search result on one account and tap or drag the pin on another.
2. As administrator, approve the two recipient organisations from **Verification requests**. On each owner account, refresh Home and verify the role tabs, status and zero confirmed pickups. Relaunch one signed-in account to verify SecureStore restoration. [Synthetic administrator setup](../README.md#provision-a-synthetic-administrator)
3. As the donor, compare nearby map markers and list results at a 5 km radius. Verify that a distant recipient is excluded. Post one fictional donation with rice, dal and mixed vegetables and a future deadline. Check that Post Food displays the donor's saved location for pickup. Opening the donor donation should show **No upcoming pickup**. Check that the Browse card shows the donor name above the three food items.
4. Recipient A selects **Reserve**. Recipient B should no longer find the donation in Browse or be able to reserve it from an already-open detail. As A, tap **Directions** and check Google Maps opens the pinned pickup place. Back in FoodBridge, verify the pickup card displays the location label without placeholder text or coordinates. Cancel as A, confirm the donation reappears, and reserve it as B. Verify sender and recipient active counts and the immutable pickup place after the donor changes the primary pin.
5. As the donor, open the awaiting-pickup donation, or pull down to refresh if it is already open. Generate one code from the inline handover panel. Confirm from recipient B's pickup. Refresh all three Home screens and compare the counts below. Confirm the listing moves to donor History and precise pickup details disappear from both sides' history.
6. Exercise Android Back and TalkBack from both role roots. Check Home → secondary tab → another tab → Back in visit order, dedicated workflows returning to their origin, and normal system exit from Home. Check the selected tab announcement, keyboard and modal dismissal, and readability at a larger font setting. Sign out and confirm Back cannot restore a protected screen.
7. Check that the list remains usable during a tile-provider interruption while the local API remains reachable. Separately interrupt the local API after Home has loaded and check the last confirmed totals and timestamp are read-only. Confirm precise pickup fields and the donor's visible code are hidden during uncertain access. Restore connectivity, refresh Home, and check the accepted OTP redisplay policy through a fresh status read. [OTP retention acceptance](SHOWCASE_CHECKPOINT_3.md#final-otp-retention-android-acceptance)
8. After changing the donor location, confirm new discovery uses the new pin and any existing pickup still uses the original destination. After changing a verified recipient's location, confirm that the recipient stays verified and the administrator queue stays clear.

| Committed state | Donor confirmed pickups | Recipient A | Recipient B | Active pickups for donor / A / B |
| --- | ---: | ---: | ---: | ---: |
| A reserves | 0 | 0 | 0 | 1 / 1 / 0 |
| A cancels and B reserves | 0 | 0 | 0 | 1 / 0 / 1 |
| B confirms | 1 | 0 | 1 | 0 / 0 / 0 |
| Exact replay of B's confirmation (automated MySQL test) | 1 | 0 | 1 | 0 / 0 / 0 |

Read `/api/v1/users/me/home` with each synthetic account and compare Home with the committed rows for the demo listing. Use a local read under the application account. In the query, substitute the synthetic listing ID from the donor’s listing detail. Only count rows for this listing when all three demo accounts are fresh. Record the totals in the matrix evidence without keeping session or handover secrets.

```sql
SELECT r.recipient_org_id, COUNT(DISTINCT r.id) AS confirmed_pickups
FROM reservations AS r
JOIN donations AS d ON d.id = r.donation_id
WHERE d.id = '<synthetic listing UUID>' AND d.listing_kind = 'SYNTHETIC'
  AND r.status = 'COMPLETED'
GROUP BY r.recipient_org_id;
```

The final state should have one group for the confirmed pickup and a count of one. The donor count increases by one. The other recipient's count remains zero.

## Portfolio screenshots

The five Android captures in `docs/screenshots/` show donor Discover with the map and list, recipient Browse, recipient pickup history with completed handovers, donor Home and recipient Home. The Home captures show each organisation's own confirmed pickup total. The captures use fictional organisation and donation details and show approximate discovery only. [Screenshot gallery](../README.md#android-showcase-screenshots) · [System and handover diagrams](ARCHITECTURE.md)

## Consolidated verification

Use the dedicated disposable schema exclusively for the test run. From `backend/`, run the block in native Windows PowerShell 5.1.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m alembic -x target=test current --check-heads
if ($LASTEXITCODE) { throw 'Expected the disposable schema at the current migration head.' }
& $python -m pytest -x --tb=short
if ($LASTEXITCODE) { throw 'Backend regression failed.' }
& $python -m alembic -x target=test current --check-heads
if ($LASTEXITCODE) { throw 'Disposable migration head check failed.' }
& $python -m alembic -x target=test check
if ($LASTEXITCODE) { throw 'Disposable schema comparison failed.' }
& $python -m ruff check .
if ($LASTEXITCODE) { throw 'Backend lint failed.' }
& $python -m ruff format --check .
if ($LASTEXITCODE) { throw 'Backend format check failed.' }
& $python -m pip check
if ($LASTEXITCODE) { throw 'Backend dependency check failed.' }
```

Confirm the development schema is at `0013` with `alembic current --check-heads` and `alembic check` using the dedicated migration account. From `mobile/`, run the mobile acceptance block.

```powershell
npm test
if ($LASTEXITCODE) { throw 'Mobile regression failed.' }
npm run typecheck
if ($LASTEXITCODE) { throw 'Mobile type check failed.' }
npm run lint
if ($LASTEXITCODE) { throw 'Mobile lint failed.' }
npx expo install --check
```

Record any compatibility recommendations with the installed versions. Dependency upgrades, installable Android builds, signing, publication and Git release actions have separate decisions.

## Requirements acceptance

| Matrix rows | Evidence to record |
| --- | --- |
| 1, 30 | Emerald showcase, welcome and auth, both role tab sets, Android Back, TalkBack, large text and loading, empty, error and offline states. |
| 2–7, 20–21, 26 | Session and role protection, current organisation onboarding and review, owned places and retained declared-donation and request contracts. |
| 8-11, 13-14, 17 | Real primary pins and pickup pins, radius filtering in both directions, distant exclusion, map/list parity, fallbacks and immutable authorised destination. Checkpoint 4 evidence covers the legacy city filter. |
| 15-20, 32 | Exclusive whole-donation booking, competing recipients, cancellation and rebooking, expiry, pickup privacy, OTP retry and retention, terminal history and outage recovery. |
| 28 | Donor and winning recipient Home counts increase once. The other recipient stays at zero. Exact replay preserves the counts. |
| 34, 36 | Native regression, schema comparison, reproducible setup, diagrams, reviewed screenshots and device walkthrough. |
| 12, 22–25, 27, 29, 31, 33, 35, 37–38 | Deferred, optional and excluded work follows the approved matrix and Checkpoint 4 decisions. |

The row 34 reference to `0008` is historical. The accepted Checkpoint 4 schema is `0010`. Device location under row 12 remained deferred in the accepted Checkpoint 4 implementation. [Approved matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix) · [Accepted Checkpoint 4 decisions](DECISIONS.md#checkpoint-4-map-and-geography-implementation-2026-12-11)

# Checkpoint 1 - post and browse

**Accepted on 2026-12-08.** Amit confirmed the full physical acceptance on Android 13 with Expo Go 58.0.5. Checkpoint 1 is frozen. The previous request-driven P2.4e was superseded before completion. FoodBridge uses fictional records and synthetic accounts for the portfolio demonstration.

Checkpoint 1 backend verification passed on 2026-12-07 in native Windows PowerShell 5.1. All 653 backend tests passed in 23.19 seconds. The disposable schema reached `0007 (head)` and Alembic found no new upgrade operations. The accepted mobile regression is 91 passing tests.

## Disposable MySQL and development boundary

Revision `0007` adds `donations.listing_kind` and one check constraint. MySQL classifies rows already present as `DECLARED` using the column default. Preparation, declaration and idempotency data are preserved. The check permits only the two known kinds and requires null preparation for synthetic listings. The service creates no declaration row for synthetic listings. Existing declared writes and replay use the original validation and request fingerprint. The downgrade requires the guarded disposable account and refuses if synthetic listings exist.

The same table-scoped `ALTER` and existing `CREATE`, `INSERT` and read permissions used for `0006` cover this revision. Check the effective permissions if the local grants changed. Runtime grants stay unchanged.

For future disposable verification, run serially against the configured disposable schema. The Checkpoint 1 regression above is already accepted.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$python = '.\.venv\Scripts\python.exe'
& $python -m pytest -x --tb=short
if ($LASTEXITCODE -ne 0) { throw 'Backend regression failed.' }
& $python -m alembic -x target=test current --check-heads
if ($LASTEXITCODE -ne 0) { throw 'Disposable revision check failed.' }
& $python -m alembic -x target=test check
if ($LASTEXITCODE -ne 0) { throw 'Disposable schema comparison failed.' }
```

## Approved development upgrade

Stop Uvicorn and every other development database writer. Run the [consolidated migration script](../scripts/upgrade-showcase-0007.ps1) in native Windows PowerShell 5.1. It prompts for the dedicated account password and again for the native MySQL dump. The backup and verification files stay under `C:\Users\amitg\FoodBridgeBackups`.

```powershell
& 'C:\Users\amitg\Projects\FoodBridge\scripts\upgrade-showcase-0007.ps1'
```

The script checks the authenticated target and `0006` marker, verifies table and row coverage and the saved SHA-256, and records the original donation columns separately. After upgrading it compares per-table counts and ordered row hashes and verifies `0007 (head)`, Alembic schema consistency and `DECLARED` classification. Keep writers stopped until it reports success. If a step fails, inspect the schema and revision before any retry. A verified dump is retained for recovery. The procedure does not exercise a restore.

**Development result.** The approved upgrade completed from `0006` to `0007 (head)`. The backup passed dump coverage and SHA-256 checks. All 205 rows across 10 application tables were preserved. The per-table counts matched, the original donation fields and other application table data matched, and all pre-existing donations were classified `DECLARED`. Alembic detected no schema differences. Restoring the backup remains untested.

## Physical Android 13 walkthrough

After the development migration script reports success, start Uvicorn on TCP loopback with proxy headers disabled. The demo switch defaults to false and is scoped to this terminal.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$env:FOODBRIDGE_DEMO_MODE = 'true'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

Stop any running Metro instance for FoodBridge with Ctrl+C. Keep the API running. Connect the Android 13 phone, then start Metro from a second Windows PowerShell window. Force-stopping Expo Go preserves its data.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\mobile'
$adb = 'C:\Users\amitg\AppData\Local\Android\Sdk\platform-tools\adb.exe'
& $adb -d shell am force-stop host.exp.exponent
& $adb -d reverse tcp:8000 tcp:8000
if ($LASTEXITCODE -ne 0) { throw 'API USB forwarding failed.' }
& $adb -d reverse tcp:8081 tcp:8081
if ($LASTEXITCODE -ne 0) { throw 'Metro USB forwarding failed.' }
foreach ($route in @('health', 'ready')) {
    $check = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8000/api/v1/$route" -ErrorAction Stop
    if ($check.StatusCode -ne 200 -or (ConvertFrom-Json $check.Content).status -ne 'ok') {
        throw "Backend $route check failed."
    }
}
$env:EXPO_PUBLIC_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
npm exec -- expo start --go --localhost --port 8081 --clear
```

1. **Donor.** Sign in as the verified donor owner. Start at **My donations**. Post a fictional meal using the five fields, including an owned fictional pickup location and a future deadline selected with both native dialogs. Confirm that dismissing a dialog keeps the previous value. Open details, change name and servings, and verify the updates. Check **History** and **Profile** navigation.
2. **Recipient.** Sign in as the verified recipient without setting up a location. **Browse food** opens directly. Refresh, filter by meal type and open the listing. Verify the meal, donor organisation display name, available servings and deadline. Verify that there is no precise pickup address, coordinates, handling data, request form or reservation action. The Pickups tab belongs to the next checkpoint.
3. **Lifecycle and isolation.** Cancel the listing from the donor account and confirm it remains in donor history. Refresh the recipient feed and confirm that the listing disappears and its former detail is unavailable. Check a closed, elapsed or fully reserved synthetic fixture when available. Try a wrong-role deep link, then sign out and confirm Back cannot reopen protected data. Check loading and retry feedback and verify accessible labels and touch targets with TalkBack. Record the Android and Expo Go versions and the pass or failure for each group.

Synthetic listings carry no food safety or allergen assurance. Any future real-food use requires a separately reviewed food safety and allergen policy.

## Android acceptance and final selector review

On 2026-12-08, Amit confirmed all 18 functional checklist items passed on physical Android 13 using Expo Go 58.0.5. This result covers the build before the final pickup-location selector refinement.

A read-only development check on 2026-12-08 found no synthetic CLOSED listings, elapsed OPEN listings or fully reserved OPEN listings still within their pickup window. Those fixture cases have no recorded physical-device result.

On 2026-12-08, Amit accepted the pickup-location refinement after all 10 physical Android 13 checks passed.

- Compact selector
- Search and selection
- Pagination
- Duplicate labels
- Add new location
- Dismiss selector
- Edit donation
- Back navigation in the selector and form flows
- Error recovery
- Accessibility

## Final navigation acceptance

On 2026-12-08, the verified diagnostic bundle on Android 13 and Expo Go 58.0.5 received physical Back in JavaScript from donor Profile and donor History. The old handlers returned to My donations on both presses, and Expo Go stayed in the foreground with the same process. Android blocked the injected ADB Back event. The earlier failure did not reproduce after a clean restart and its cause remains unconfirmed. The temporary diagnostics have been removed.

After Metro reports it is waiting on port 8081, open FoodBridge at exp://127.0.0.1:8081 in Expo Go. Use the Android system Back button or gesture for this checklist.

On 2026-12-08, Amit confirmed the clean build returned from Profile to History and then to My donations using Android Back. The device hierarchy showed one actionable control per donor tab and Donations selected on return. Amit subsequently confirmed that all 11 remaining physical Android navigation checks passed and accepted the persistent bottom bar, chronological Back behavior and diagnostic cleanup.

| Check | Accepted result |
| --- | --- |
| Donor main screens | Donations, History and Profile appear in order. The bar stays fixed while content scrolls and clears the system navigation area. The active tab is highlighted and TalkBack announces labels and selection. |
| Donor previous tab | Both orders return to the last secondary tab and then to Donations. Back also works after a single secondary visit, and the highlight follows each transition. |
| Donor tab revisits and exit | Revisits appear once in Back history. Tapping Donations starts a fresh history, and Back at the root exits normally. |
| Donation workflows | Back from a donation opened through either list returns to that list. Back from Edit returns to the same detail, and Back from Post food returns to My donations. The bar is hidden on focused screens. |
| Pickup location selector | Back closes the selector and preserves the Post food draft. |
| Recipient and isolation | Only Browse and Profile appear. Profile and listing details return to Browse, and Browse allows normal exit. Donor deep links remain inaccessible. Back after sign-out cannot restore either account's protected screens. |
| Clean build | A single bar appears. The diagnostic banner and Metro anchor deprecation warning are absent. |

## Organisation verification UI acceptance

On 2026-12-08, Amit confirmed all five final verification checks on physical Android 13 with Expo Go 58.0.5.

| Check | Result |
| --- | --- |
| Verified donor | PASS. A compact green Verified checkmark appears and the manual verification refresh button is hidden. |
| Verified recipient | PASS. The same indicator and action visibility apply to recipient accounts. |
| Automatic status refresh | PASS. Opening Manage organisation loads the latest verification status automatically. |
| Unverified organisation | PASS. Manual verification refresh remains available for unverified states. |
| Error recovery | PASS. The screen offers a retry after lookup failure and recovers when the connection returns. |

## Remaining limitations

- CLOSED, elapsed OPEN and fully reserved OPEN listings lacked physical lifecycle fixtures. Their physical results remain unrecorded.
- Backup restoration remains untested. The original Android Back failure cause remains unconfirmed. The clean build passed the final navigation checks.
- Expo SDK and tooling updates remain deferred. The accepted dependency pins and lockfiles apply to this baseline.
- Checkpoint 2 owns reservations, pickup management and the Pickups tab. The app uses synthetic data and keeps precise pickup details private in browse results.

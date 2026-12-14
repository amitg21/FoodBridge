# Showcase checkpoint 4 - maps and geographical discovery

**Accepted and frozen on 2026-12-12.** All five integrated physical Android checklist groups passed. The accepted development schema is `0010`.

The accepted implementation commit is `e6a4c6cb168d4fffe9d0d57fd5e3c2b2b61143b8` on `develop`. The approved milestone merge is `2caee20c3f21571d1ff789a7ec0abc02721017ea` on `main`. The local and GitHub branches matched their respective commits after syncing, and both commits have the same tree. [Checkpoint 5 handoff](CHECKPOINT_5_HANDOFF.md)

## Consolidated acceptance evidence

| Check | Result |
| --- | --- |
| Backend regression | 702 passed in 44.78 seconds, including MySQL. The run reported 22 existing `Result.tuples()` deprecation warnings. |
| Mobile regression | 125 passed. TypeScript and ESLint passed. |
| Dependencies and build | Ruff lint and format, `pip check`, the local Expo SDK manifest check, and the Android development bundle export passed. |
| Schema and preservation | Development and disposable MySQL reached `0010` with clean Alembic comparisons. Development migration preserved 417 original rows across 13 tables. The protected backup passed coverage and SHA-256 verification. |
| Physical Android | Five integrated checklist groups passed, covering onboarding, review, discovery, outages, pickup privacy, OTP and navigation. [Physical acceptance](#integrated-android-acceptance) |

## Approved baseline and scope

Implementation started at `4217aac2b1c4dc9e3de39cc9ff11cca73185aef5` on `develop`. Checkpoints 1 through 3 were already accepted. All six physical Android spike checks passed with Expo Go `58.0.5`, including map rendering and attribution, pin selection, provider failure fallback, Back, session restoration, and the existing date and time pickers. The implementation uses `react-native-maps@1.29.11`.

The [approved requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix) covers primary location and review in rows 3-4, 11 and 26, discovery and distance in rows 8-10 and 13, and private directions and pickup preservation in rows 14 and 17. Rows 1-2, 5-7, 15-16, 18-21, 30, 32, 34 and 37-38 cover the frozen behaviour, acceptance and scope limits. Optional device location in row 12 remains deferred under the dependency approval.

## Stage 1 - disposable MySQL and revision 0010

The last native rehearsal retry reported three extra catalog tables. They match the first three DDL statements in the earlier `0010` attempt. Its original MySQL error was unavailable. The rehearsal now checks the disposable account's effective migration grants before running the migration cycle.

The migration slice passed 399 non-MySQL tests, including the recovery guards, and Ruff lint and format checks. Alembic renders the reviewed `0009` to `0010` SQL exactly. Amit's native inspection confirmed `0009`, three empty catalog tables, and a single missing `ALTER` grant on `foodbridge_test.locations`. After applying the table-scoped test grant, native recovery removed the three empty catalog tables and confirmed revision `0009` was intact. The disposable migration rehearsal then passed in 6.80 seconds and left the test schema at `0010`. This verifies source-reflected preservation, seed and legacy location defaults, and the final Alembic comparison on the disposable schema.

Stop processes writing to `foodbridge_test`. In native Windows PowerShell, run the read-only inspection.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
.\.venv\Scripts\python.exe -m app.cli.recover_test_geography
```

If the inspector reports only `locations: missing ALTER`, open the local MySQL administrator session in native PowerShell. Enter the MySQL root password at the prompt.

```powershell
& 'C:\Program Files\MySQL\MySQL Server 26.10\bin\mysql.exe' --protocol=TCP --host=127.0.0.1 --port=3306 --user=root --password
```

Run the table-scoped grant at the `mysql>` prompt.

```sql
GRANT ALTER ON `foodbridge_test`.`locations` TO 'foodbridge_test'@'127.0.0.1';
EXIT;
```

Once the inspection succeeds, recover the disposable state and run the focused rehearsal from the same directory.

```powershell
.\.venv\Scripts\python.exe -m app.cli.recover_test_geography
if ($LASTEXITCODE -ne 0) { throw 'Disposable schema inspection stopped.' }
.\.venv\Scripts\python.exe -m app.cli.recover_test_geography --apply
if ($LASTEXITCODE -ne 0) { throw 'Disposable schema recovery stopped.' }
.\.venv\Scripts\python.exe -m pytest -q tests/test_mysql.py::test_alembic_upgrade_on_isolated_mysql
```

Recovery checks the exact test account and schema, foreign key checks, the `0009` marker, the original shape of `locations`, the catalog definitions and zero catalog rows. It removes only the three confirmed empty catalog tables. A different schema or nonempty catalog requires inspection. The rehearsal verifies source-reflected row preservation, unmapped legacy locations, expected seeds, and a clean Alembic comparison at `0010`.

Review [the generated SQL](showcase-0009-to-0010.sql) after the disposable result. Development execution uses the [guarded migration script](../scripts/upgrade-showcase-0010.ps1) with a private verified backup. Development `0010` execution requires separate approval.

## Stage 2 - location review, discovery and directions

The integrated candidate implements verified primary-location submission and review, map and list discovery for donors and recipients, and scoped directions from immutable pickup geography. It preserves the existing role tab roots. The approved `react-native-maps@1.29.11` pin and its GeoJSON types are the only dependency additions.

The initial checks passed 414 non-MySQL backend tests, 125 mobile tests, TypeScript, ESLint, Ruff lint and format, and `pip check`. The local Expo SDK manifest check and Android development bundle export passed. The first native feature run passed 91 of 92 tests in 11.55 seconds. The failing test omitted the required city filter from the expiry request. The expiry list and post-cancellation detail requests now use the same geographic context as the rest of the test. The corrected test passed on MySQL in 1.87 seconds, followed by the first full backend run with 702 passed in 32.44 seconds and 22 existing SQLAlchemy `Result.tuples()` deprecation warnings.

To repeat the focused feature tests, use native PowerShell and the dedicated disposable account. The full backend suite already passed.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
.\.venv\Scripts\python.exe -m pytest -q tests/test_organisations_mysql.py tests/test_donations_mysql.py tests/test_reservations_mysql.py
```

## Stage 3 - development migration and integrated Android acceptance

The approved guarded development migration reached `0010`. Verification matched all 417 original rows across 13 tables against the protected backup and confirmed the catalog seeds and clean Alembic metadata. The backup passed coverage and SHA-256 checks. The backup and evidence remain in the protected local directory. FoodBridge's interactive migration and administrator CLI prompts display `*` for each password character. A post-upgrade FastAPI check against the live development schema returned HTTP 200 for health and readiness and HTTP 401 for unauthenticated geography catalog access.

### Launch the integrated Android build

In the backend PowerShell window, start FastAPI with the demo flag for this session.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$env:FOODBRIDGE_DEMO_MODE = 'true'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

Connect the Android phone by USB and approve USB debugging. In a separate PowerShell window, confirm ADB shows one authorised device, forward both ports, and start Expo Go on the existing SDK 58 baseline.

```powershell
$adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
& $adb devices
& $adb -d reverse tcp:8000 tcp:8000
& $adb -d reverse tcp:8081 tcp:8081
Set-Location 'C:\Users\amitg\Projects\FoodBridge\mobile'
$env:EXPO_PUBLIC_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
npm exec -- expo start --go --localhost --port 8081 --clear
```

Open `exp://127.0.0.1:8081` in Expo Go if needed. Use fictional accounts and places. For a first end-to-end run, use Lake City and West Landing for both roles, and let the recipient opt in to coarse-area publication. Approve each current submission using the existing administrator workflow and its current status and version. [Checkpoint 4 API](API.md#checkpoint-4-geography)

### Integrated Android acceptance

Amit confirmed all five checklist groups on the physical Android device.

| Area | Result | Verified behaviour |
| --- | --- | --- |
| Organisation onboarding and review | PASS | Both roles used native pin selection and manual fallback. Review submission, approval version, legacy manual origin and the active pickup block on material primary changes worked. |
| Geographic discovery | PASS | Donor organisation and recipient donation results agreed in map and list views. City, radius, category, servings, pagination, coarse markers and publication consent worked. |
| Provider and API outages | PASS | An isolated map provider failure left the schematic and list available. A separate API outage used read-only cached states. |
| Pickup privacy and handover | PASS | Saved-place edits preserved frozen directions. Legacy text guidance, wrong-account and expired-access checks, split pickup, OTP completion and history passed. |
| Navigation | PASS | Android Back and the existing role tabs worked. |

Checkpoint 5 retains the Home dashboards, statistics, final UI and portfolio release.

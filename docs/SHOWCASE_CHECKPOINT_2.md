# Checkpoint 2 - reserve and collect

**Accepted and frozen on 2026-12-09.** All 25 physical Android checks passed. Development and disposable MySQL reached `0008 (head)` with clean Alembic comparisons. The scope covers direct serving reservations, pickup management, release, and history for the synthetic showcase. [Active roadmap](../ROADMAP.md#active-roadmap--direct-pickup-showcase)

## Consolidated verification

The user confirmed the final native Windows PowerShell verification on 2026-12-09.

| Verification | Accepted result |
| --- | --- |
| Focused historical migration test | 1 passed in 4.48 seconds |
| Consolidated backend regression | 666 passed in 23.86 seconds |
| Development and disposable MySQL revision | `0008 (head)` |
| Alembic schema comparison | No new upgrade operations detected on either target |
| Previously accepted mobile regression | 116 passed |

The earlier implementation review also passed Ruff lint and formatting, `pip check`, TypeScript, ESLint and Android bundle export.

### Historical migration fixture recovery

The first native run stopped at the `0005` donation snapshot after 379 passing tests. The query used current model columns and selected `pickup_snapshot`, which first exists at `0008`. The persisted donation then blocked deletion of the fixture location. The corrected test reflects each snapshot at its source revision and registers child-to-parent cleanup before reading the first snapshot. The native rerun passed as recorded above.

Before retrying in native PowerShell, run this read-only inspection from `backend/`. It checks both the configured and authenticated disposable target and prints the revision, table definitions and row counts without printing stored row contents.

```powershell
$python = '.\.venv\Scripts\python.exe'
@'
from sqlalchemy import inspect
from app.core.config import load_test_database_settings
from app.core.database import Database

settings = load_test_database_settings()
if settings.port != 3306:
    raise SystemExit('Expected the isolated MySQL listener on port 3306.')
database = Database(settings)
try:
    with database.engine.connect() as connection:
        target = connection.exec_driver_sql('SELECT DATABASE(), CURRENT_USER()').one()
        if target != ('foodbridge_test', 'foodbridge_test@127.0.0.1'):
            raise SystemExit('Unexpected authenticated database or account.')
        tables = sorted(inspect(connection).get_table_names())
        print('Tables:', ', '.join(tables))
        if 'alembic_version' in tables:
            print('Revision:', connection.exec_driver_sql('SELECT version_num FROM alembic_version').scalars().all())
        quote = connection.dialect.identifier_preparer.quote_identifier
        for table in tables:
            name = quote(table)
            print(connection.exec_driver_sql(f'SHOW CREATE TABLE {name}').one()[1])
            print('Rows:', connection.exec_driver_sql(f'SELECT COUNT(*) FROM {name}').scalar_one())
finally:
    database.engine.dispose()
'@ | & $python -
if ($LASTEXITCODE) { throw 'Disposable schema inspection failed.' }
```

Native inspection confirmed revision `0005` and ten residual rows. Recovery succeeded on the disposable schema. The [guarded recovery script](../scripts/recover-migration-fixture-0005.ps1) identifies all ten fixture rows, checks their relationships and deletes them by primary key in dependency order inside one transaction with foreign keys enabled. It verifies empty application tables and an intact `0005` schema and revision before commit. The corrected focused migration test then passed, followed by the consolidated regression and clean `0008` schema comparison. For this historical recovery procedure, stop other disposable-schema writers and run from `backend/` with the existing `TEST_DB_*` settings. The first command is read-only. If either command stops, inspect the reported discrepancy before retrying.

```powershell
& ..\scripts\recover-migration-fixture-0005.ps1
& ..\scripts\recover-migration-fixture-0005.ps1 -Apply
```

After inspection confirms a consistent, empty disposable schema, run the focused test. Proceed to the consolidated commands below only if this passes.

```powershell
& $python -m pytest -x --tb=short tests/test_mysql.py::test_alembic_upgrade_on_isolated_mysql
if ($LASTEXITCODE) { throw 'Focused disposable migration regression failed.' }
```

### Regression commands for reference

Use the guarded disposable MySQL schema for the backend suite. The suite cycles migrations, compares `0007` rows before and after the additive upgrade, and exercises real concurrent reservation transactions. Run serially from `backend/` with the existing isolated `TEST_DB_*` configuration.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pytest -x --tb=short
if ($LASTEXITCODE) { throw 'Backend regression failed.' }
& $python -m alembic -x target=test current --check-heads
if ($LASTEXITCODE) { throw 'Disposable revision check failed.' }
& $python -m alembic -x target=test check
if ($LASTEXITCODE) { throw 'Disposable schema comparison failed.' }
& $python -m ruff check .
if ($LASTEXITCODE) { throw 'Backend lint failed.' }
& $python -m ruff format --check .
if ($LASTEXITCODE) { throw 'Backend formatting check failed.' }
& $python -m pip check
if ($LASTEXITCODE) { throw 'Backend dependency check failed.' }
```

From `mobile/` run the existing checks.

```powershell
npm run test
npm run typecheck
npm run lint
```

## Accepted development migration

The approved development upgrade preserved **244 existing rows across ten application tables** from `0007` to `0008`. The native dump passed completeness, table and row coverage, revision-marker and SHA-256 verification. Counts and ordered row hashes matched for all original tables, using the `0007` donation projection that includes `listing_kind`. The new `reservations` table was empty immediately after the upgrade. All existing `pickup_snapshot` values were null and the existing listing classifications were preserved. Alembic found no schema differences.

### Migration procedure for reference

Offline review passed PowerShell parsing, embedded Python compilation, and comparison of the generated SQL with Alembic output. Synthetic tests covered missing grants, malformed or incomplete dumps, checksum mismatch, schema projection, data drift, and retry refusal after a DDL attempt.

1. Review the [revision 0008 source](../backend/alembic/versions/0008_direct_reservations.py) and the [generated 0007-to-0008 offline SQL](showcase-0007-to-0008.sql). The offline SQL is for review. The PowerShell procedure runs Alembic with the authenticated migration account so the online checks apply.
2. After separate approval, stop Uvicorn, every other development database writer, and any terminal transcript. Run the [consolidated upgrade script](../scripts/upgrade-showcase-0008.ps1) in native Windows PowerShell 5.1. It prompts for the dedicated account password and again for the native MySQL dump. It creates a new protected run directory under `C:\Users\amitg\FoodBridgeBackups`.

```powershell
& 'C:\Users\amitg\Projects\FoodBridge\scripts\upgrade-showcase-0008.ps1'
```

3. The script checks the authenticated `foodbridge_dev` and `foodbridge_migrate@127.0.0.1` target, exact `0007` revision, baseline schema, and scoped grants. The existing database grants plus table-scoped `ALTER` on `donations` cover the intended upgrade. No privilege change has been identified. If preflight reports a missing grant, review the reported table and privilege before changing anything. [Dedicated account setup](../README.md#configure-local-mysql-for-p07)
4. The script verifies dump completeness, table and row coverage, the `0007` marker and the saved SHA-256. It compares counts, ordered row hashes and schema evidence across all ten original application tables before the dump, immediately before DDL, and after the upgrade. The frozen donation projection includes `listing_kind`, so hashes cover each existing listing's classification. Success requires `0008 (head)`, a clean Alembic comparison, an empty `reservations` table, and null pickup snapshots for all existing donations. Keep the backup and evidence private. A backup restore has yet to be exercised.
5. Keep writers stopped if the script stops after recording `foodbridge-dev-0008-attempt.json`. MySQL can commit the snapshot column and check before the reservation table or Alembic marker. The script records the attempt before DDL and blocks a second attempt. Review the protected evidence, current revision, table definitions and row preservation before authorising any recovery. If a verification step failed after `0008` was recorded, diagnose and verify the completed schema before restarting the API. An automatic downgrade is available only to the disposable test target under its guards. [Partial migration recovery](DATABASE.md#recovering-from-a-partially-applied-migration)
6. After the script reports success, restart the API under its runtime account. Confirm `/api/v1/health` and `/api/v1/ready` return HTTP 200 over loopback before starting Android acceptance.

## Physical Android 13 acceptance

**25 of 25 passed on 2026-12-09.** The walkthrough uses one verified donor owner, two separately verified synthetic recipient organisations, and fictional locations. Start the demo backend and forward ports `8000` and `8081` over USB. From `mobile/`, start Metro with `npm exec -- expo start --go --localhost --port 8081 --clear`. [Android 13 and Expo Go 58.0.5 setup](SHOWCASE_CHECKPOINT_1.md#physical-android-13-walkthrough)

| Group | Accepted checks |
| --- | --- |
| Reservation and allocation, 6/6 | Recipient A reserved 3 servings. Recipient B reserved the remaining 7. The fully booked donation disappeared from Browse. Donor counts were correct. A duplicate active reservation was blocked. Each recipient saw only its own pickup. |
| Cancellation and history, 5/5 | Recipient A's cancellation released 3 servings. The cancelled pickup appeared in history without its address. The donor could not edit the previously reserved donation. The donor could not cancel while a reservation remained active. After both cancellations, the donor could cancel the listing. |
| Expiry, 4/4 | The reservation became Expired at the deadline. Precise pickup details were hidden. Expiry released servings exactly once. The elapsed donation remained absent from Browse. |
| Privacy and recovery, 4/4 | Cross-organisation pickup access was blocked. Switching accounts cleared protected pickup data. Offline or background recovery protected details. Suspended organisation restrictions worked. |
| Navigation and interface, 6/6 | Recipient tabs showed Browse, Pickups and Profile. Active tab highlighting worked. Chronological Android Back worked with Pickups. Back from pickup detail returned to its originating screen. Donor navigation retained its established behaviour. Quantity input and accessibility labels worked. |

## Limitations and handover

- Backup restoration remains untested. Compatible Expo SDK and tooling dependency updates remain deferred. The historical Android Back failure cause remains unconfirmed. [Checkpoint 1 limitations](SHOWCASE_CHECKPOINT_1.md#remaining-limitations)
- Pickup expiry becomes effective at the server deadline. Bounded cleanup on pickup list reads releases stored servings as the backlog is processed. [Database contract](DATABASE.md#checkpoint-2-direct-reservation-transactions)
- Checkpoint 3 owns secure in-app OTP handover and exactly-once completion. It will consume an existing active reservation and move its servings from reserved to completed atomically, including when available servings are zero.
- At Checkpoint 2 closure, the four-checkpoint roadmap assigned dashboards, statistics, polish and release preparation to Checkpoint 4. The approved scope amendment assigns geographical discovery to Checkpoint 4 and moves release work to Checkpoint 5. [Active roadmap](../ROADMAP.md#active-roadmap--direct-pickup-showcase)

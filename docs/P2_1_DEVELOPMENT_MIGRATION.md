# FoodBridge revision 0005 verification and development upgrade

## Verify locally in Windows PowerShell 5.1

Use the existing virtual environment, installed mobile dependencies and dedicated MySQL accounts. Confirm the listener, both schema revisions and all three accounts with read-only SQL. Each client prompts privately for its password. Close other processes using the disposable test schema before running the suite.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge'
git status --short --branch
Get-Service -Name MySQL2610
Get-NetTCPConnection -State Listen -LocalPort 3306,33060 -ErrorAction SilentlyContinue |
    Select-Object LocalAddress, LocalPort

$mysqlBin = 'C:\Program Files\MySQL\MySQL Server 26.10\bin'
$mysql = Join-Path $mysqlBin 'mysql.exe'
$inspectSql = @'
SELECT VERSION(), DATABASE(), CURRENT_USER(), CURRENT_ROLE(),
       @@GLOBAL.partial_revokes, @@SESSION.sql_mode, @@collation_database;
SHOW COLLATION LIKE 'utf8mb4_0900_bin';
SHOW GRANTS;
SELECT version_num FROM alembic_version;
SHOW TABLES;
'@
$mysqlLocal = @('--protocol=TCP', '--host=127.0.0.1', '--port=3306', '--password')
$targets = @(
    @{ User = 'foodbridge_app'; Schema = 'foodbridge_dev' },
    @{ User = 'foodbridge_migrate'; Schema = 'foodbridge_dev' },
    @{ User = 'foodbridge_test'; Schema = 'foodbridge_test' }
)
foreach ($target in $targets) {
    & $mysql @mysqlLocal ("--user=" + $target.User) ("--database=" + $target.Schema) "--execute=$inspectSql"
    if ($LASTEXITCODE -ne 0) { throw "Read-only inspection failed for $($target.User)." }
}
```

Expect the classic listener at `127.0.0.1:3306`, no X Protocol listener, a strict SQL mode and the exact collation available. Expect `foodbridge_dev` at `0004` prior to the separately approved upgrade. The disposable test schema may already be at `0005` after a test run. Confirm the authenticated user and schema for each account. Compare grants with the [documented account scopes](../README.md#provision-dedicated-local-accounts) and the existing `organisations` ALTER grants used for revision `0004`. Verify the runtime account has only the documented schema DML and no active role. With `partial_revokes=0`, check the literal underscore escaping in schema-level grants. Record any missing privilege and its exact scope for review.

Run the following serially. The full backend run includes the guarded migration cycle, MySQL concurrency tests and a read-only development connectivity check. The migration fixture refuses a populated, unrelated or partially migrated test schema.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$python = '.\.venv\Scripts\python.exe'
& $python -m alembic heads
if ($LASTEXITCODE -ne 0) { throw 'Alembic source check failed.' }
& $python -m pytest -x --tb=short
if ($LASTEXITCODE -ne 0) { throw 'Backend regression failed.' }
& $python -m alembic -x target=test current --check-heads
if ($LASTEXITCODE -ne 0) { throw 'Disposable test revision check failed.' }
& $python -m alembic -x target=test check
if ($LASTEXITCODE -ne 0) { throw 'Disposable test schema comparison failed.' }
& $python -m ruff check .
if ($LASTEXITCODE -ne 0) { throw 'Ruff lint failed.' }
& $python -m ruff format --check .
if ($LASTEXITCODE -ne 0) { throw 'Ruff format check failed.' }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed.' }

Set-Location '..\mobile'
npm.cmd run typecheck
if ($LASTEXITCODE -ne 0) { throw 'Mobile TypeScript check failed.' }
npm.cmd run lint
if ($LASTEXITCODE -ne 0) { throw 'Mobile lint failed.' }
npm.cmd test
if ($LASTEXITCODE -ne 0) { throw 'Mobile tests failed.' }
```

To diagnose the migration specifically, run `& $python -m pytest -x --tb=short tests/test_mysql.py::test_alembic_upgrade_on_isolated_mysql tests/test_supply_demand_mysql.py` from `backend/`. Run it separately from other test sessions. Expect the test schema to finish at `0005`.

## Development upgrade after explicit approval

1. Complete the disposable-test regression first. Stop Uvicorn and all other development database writers. Keep them stopped until the post-upgrade comparisons pass. Confirm `foodbridge_migrate@127.0.0.1`, schema `foodbridge_dev` and revision `0004` using the SQL above. Expect seven Phase 1 tables plus `alembic_version`. Investigate unexpected database objects before proceeding.
2. Use a protected backup directory outside the repository with access restricted to the authorized local operator. Inspect its ACL before writing. Run the following in the same PowerShell session as the SQL inspection, using that directory when prompted. For installations with additional database objects, review backup coverage first.

```powershell
$backupDir = Read-Host 'Existing protected backup directory outside the repository'
$backupDir = (Resolve-Path -LiteralPath $backupDir -ErrorAction Stop).ProviderPath
$repo = 'C:\Users\amitg\Projects\FoodBridge'
if ($backupDir -ieq $repo -or $backupDir.StartsWith($repo + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'The backup directory must be outside the repository.'
}
Get-Acl -LiteralPath $backupDir | Format-List Owner, AccessToString
```

   Check the resolved location and ACL, including inherited access. Then run the backup commands.

```powershell
$run = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$dump = Join-Path $backupDir "foodbridge-dev-0004-$run.sql"
$snapshotSql = @'
SELECT 'users', COUNT(*) FROM users
UNION ALL SELECT 'organisations', COUNT(*) FROM organisations
UNION ALL SELECT 'organisation_members', COUNT(*) FROM organisation_members
UNION ALL SELECT 'locations', COUNT(*) FROM locations
UNION ALL SELECT 'refresh_sessions', COUNT(*) FROM refresh_sessions
UNION ALL SELECT 'audit_logs', COUNT(*) FROM audit_logs
UNION ALL SELECT 'idempotency_keys', COUNT(*) FROM idempotency_keys;
CHECKSUM TABLE users, organisations, organisation_members, locations,
    refresh_sessions, audit_logs, idempotency_keys EXTENDED;
'@
$migrateClient = $mysqlLocal + @('--user=foodbridge_migrate', '--database=foodbridge_dev')
$before = & $mysql @migrateClient --batch --raw "--execute=$snapshotSql"
if ($LASTEXITCODE -ne 0 -or ($before -match '\sNULL$')) { throw 'Phase 1 snapshot failed.' }

$mysqldump = Join-Path $mysqlBin 'mysqldump.exe'
$dumpArgs = $mysqlLocal + @(
    '--user=foodbridge_migrate', '--single-transaction', '--quick', '--no-tablespaces',
    '--set-gtid-purged=OFF', '--skip-triggers', "--result-file=$dump", 'foodbridge_dev'
)
& $mysqldump @dumpArgs
if ($LASTEXITCODE -ne 0 -or (Get-Item -LiteralPath $dump -ErrorAction Stop).Length -eq 0) {
    throw 'Backup did not complete.'
}
$dumpHash = (Get-FileHash -LiteralPath $dump -Algorithm SHA256).Hash
$dumpHash | Set-Content -LiteralPath "$dump.sha256" -Encoding ASCII
if ((Get-FileHash -LiteralPath $dump -Algorithm SHA256).Hash -cne $dumpHash) {
    throw 'Backup hash verification failed.'
}
$before | Set-Content -LiteralPath "$dump.phase1-checks" -Encoding UTF8
```

3. Confirm the dump has all expected Phase 1 table definitions and its recorded hash matches before proceeding. Inspect the dump privately because it contains protected records. A restore check, if needed, uses a separately approved isolated schema.
4. Run the upgrade with the existing dedicated migration account. The protected prompt holds the password in the process environment only for the Alembic operation. Use the explicit revision.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$python = '.\.venv\Scripts\python.exe'
$migrationSettings = @{
    DB_HOST = '127.0.0.1'
    DB_PORT = '3306'
    DB_NAME = 'foodbridge_dev'
    DB_USER = 'foodbridge_migrate'
}
$saved = @{}
foreach ($name in (@($migrationSettings.Keys) + @('DB_PASSWORD'))) {
    $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$secret = Read-Host 'FoodBridge migration account password' -AsSecureString
try {
    foreach ($name in $migrationSettings.Keys) {
        [Environment]::SetEnvironmentVariable($name, $migrationSettings[$name], 'Process')
    }
    $env:DB_PASSWORD = [System.Net.NetworkCredential]::new('', $secret).Password
    $current = & $python -m alembic current
    if ($LASTEXITCODE -ne 0 -or ($current -join ' ').Trim() -cne '0004') {
        throw 'Expected the development database at revision 0004. Stop and inspect.'
    }
    & $python -m alembic upgrade 0005
    if ($LASTEXITCODE -ne 0) { throw 'Upgrade failed. Follow partial DDL recovery.' }
    $current = & $python -m alembic current --check-heads
    if ($LASTEXITCODE -ne 0 -or ($current -join ' ').Trim() -cne '0005 (head)') {
        throw 'Expected revision 0005 at the development head.'
    }
} finally {
    foreach ($name in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process')
    }
    $secret.Dispose()
}
```

5. Verify the new schema and compare Phase 1 row counts and checksums before restarting writers. Compare the three `SHOW CREATE TABLE` results with revision `0005`, including collations, enforced checks, indexes and the virtual expression. The new tables should be empty.

```powershell
$after = & $mysql @migrateClient --batch --raw "--execute=$snapshotSql"
if ($LASTEXITCODE -ne 0) { throw 'Post-upgrade Phase 1 snapshot failed.' }
if (($before -join [Environment]::NewLine) -cne ($after -join [Environment]::NewLine)) {
    throw 'Phase 1 data changed. Keep writers stopped and review.'
}
$schemaSql = @'
SELECT DATABASE(), CURRENT_USER(), version_num FROM alembic_version;
SHOW CREATE TABLE donations;
SHOW CREATE TABLE food_safety_records;
SHOW CREATE TABLE food_requests;
SELECT 'donations', COUNT(*) FROM donations
UNION ALL SELECT 'food_safety_records', COUNT(*) FROM food_safety_records
UNION ALL SELECT 'food_requests', COUNT(*) FROM food_requests;
'@
& $mysql @migrateClient "--execute=$schemaSql"
if ($LASTEXITCODE -ne 0) { throw 'New schema inspection failed.' }
```

6. Restart Uvicorn with normal runtime settings as `foodbridge_app`. From `backend/`, run `& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers`. In a second shell, check `curl.exe -fsS http://127.0.0.1:8000/api/v1/health` and `curl.exe -fsS http://127.0.0.1:8000/api/v1/ready`. Expect HTTP 200 and `{"status":"ok"}` for both. Use an existing synthetic authenticated session to check `GET /api/v1/users/me/organisation`, or refresh the owned organisation in Expo Go. Confirm the same organisation, verification status and version. Keep credentials, tokens and backup data private.

## Partial DDL recovery

MySQL commits DDL statement by statement. Capture the failing statement and error, keep writers stopped, and retain the backup. Verify the authenticated target, read the revision marker and inspect existing table definitions and row counts. Compare each created object with revision `0005` and check the Phase 1 snapshot. If the marker is still `0004` and any new table exists, inventory the partial state before a rerun. Development recovery is a separately reviewed forward repair. Verify all three tables and their constraints before any operator-approved revision reconciliation. Automatic stamping, automatic deletion of partial tables and development downgrades are outside this procedure.

## Accepted result (2026-12-05)

The local MySQL, backup, live API and physical device results were user-confirmed. The acceptance run used Windows PowerShell 5.1 and MySQL 26.10.0 with the `MySQL2610` service. The classic listener was restricted to `127.0.0.1:3306`, with no X Protocol listener. Strict SQL mode was enabled, `partial_revokes` was 0, the schema collation was `utf8mb4_0900_ai_ci`, and `utf8mb4_0900_bin` was available. All three dedicated accounts authenticated with their existing restricted grants.

| Check | Confirmed result |
|---|---|
| Backend regression | 325 tests passed in 7.27 seconds. Ruff lint and formatting and `pip check` passed. |
| Mobile regression | 28 tests passed. TypeScript and ESLint passed with zero allowed ESLint warnings. The mobile test runner emitted non-fatal `MODULE_TYPELESS_PACKAGE_JSON` warnings. |
| Test schema | `0005 (head)`. Alembic check reported no new upgrade operations. |
| Backup | The protected SQL dump was 25,987 bytes and contained all eight expected pre-migration table definitions. The directory ACL review and saved SHA-256 comparison passed. Backup restorability remains untested. |
| Development schema | `foodbridge_migrate@127.0.0.1` applied `0005` using the existing grants. The schema contained 11 tables. `SHOW CREATE TABLE` matched the approved definitions for `donations`, `food_safety_records` and `food_requests`, including the recipient organisation index. The three new tables had zero rows immediately after migration. |
| Live API | Post-migration `GET /api/v1/health` and `GET /api/v1/ready` both returned HTTP 200 with `{"status":"ok"}`. |
| Physical Android 13 | A synthetic donor signed in, saw the correct profile, loaded the Gate 1 demo organisation, saw its verified status, refreshed verification and signed out successfully. |

All seven Phase 1 table checksums matched before and after migration, measured before writers restarted. Normal authentication can subsequently change session and audit records.

| Phase 1 table | Pre-migration rows | Post-migration rows |
|---|---:|---:|
| `users` | 5 | 5 |
| `organisations` | 4 | 4 |
| `organisation_members` | 4 | 4 |
| `locations` | 1 | 1 |
| `refresh_sessions` | 15 | 15 |
| `audit_logs` | 33 | 33 |
| `idempotency_keys` | 4 | 4 |
| **Total** | **66** | **66** |

The Android smoke test covered existing Phase 1 behavior. Gate 2 remains open.

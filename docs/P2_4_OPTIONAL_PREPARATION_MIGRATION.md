# Revision 0006 migration runbook

Development execution requires separate approval. Keep `foodbridge_dev` at revision `0005` until the disposable MySQL regression passes and that approval is given.

Revision `0006` runs a single `ALTER TABLE donations MODIFY COLUMN preparation_at DATETIME(6) NULL`. It preserves every stored value and leaves the existing enforced `ck_donations_time_window` in place. MySQL allows an unknown result for this check when the preparation value is null, and rejects a known value at or after the deadline. The column has no generated or populated default. The downgrade requires strict SQL mode, an authenticated online disposable test target, and zero unknown-preparation rows. [MySQL CHECK semantics](https://dev.mysql.com/doc/refman/9.7/en/create-table-check-constraints.html)

## Accepted result 2026-12-07

The user verified the focused migration test in 3.67 seconds, all 651 backend tests in 19.60 seconds, and all 89 mobile tests. Both schemas reached `0006`, and Alembic reported no schema differences. Development retained all 157 rows across ten application tables. The pre- and post-upgrade logical dump hashes matched. The user confirmed nullable `preparation_at` and preserved constraints and indexes.

The Windows MySQL Community Server `mysqldump` client reports version `26.10.0`. Its masking-policy export defaults to on and accepts `--skip-masking-policies`. The original dump and logical snapshots reported a SELECT denial while reading server-level masking-policy metadata even though the commands returned success. Private inspection found all ten application table definitions and the Alembic table at `0005`, an end-of-dump marker, and no masking-policy definitions or column clauses. All 157 serialized application rows matched both logical snapshots, the per-table counts, and the saved SHA-256 checks. The backup is retained as the pre-upgrade application backup. The warning does not require replacing it. No import was performed. Restore of the application dump remains untested, and recovery of server-wide masking policies falls outside its scope. [MySQL column masking syntax](https://dev.mysql.com/doc/refman/26.10/en/data-masking-policy-usage.html)

## Review privileges before local verification

`ALTER TABLE` requires `ALTER`, `CREATE`, and `INSERT`. The documented schema grants already include `CREATE` and `INSERT`, plus the existing read and revision-marker privileges. The existing `ALTER` grant on `organisations` does not cover `donations`. If the effective grants still match the documented baseline, the only additional privileges for this revision are those below. A DBA can review these statements separately. Nothing in this runbook changes grants. [Existing scopes](../README.md#provision-dedicated-local-accounts) · [MySQL ALTER privileges](https://dev.mysql.com/doc/refman/9.7/en/privileges-provided.html#priv_alter)

| Stage | Additional grant if missing |
| --- | --- |
| Disposable verification | `ALTER` on `foodbridge_test.donations` to `foodbridge_test@127.0.0.1` |
| Approved development upgrade | `ALTER` on `foodbridge_dev.donations` to `foodbridge_migrate@127.0.0.1` |

The runtime account retains its existing DML privileges. Inspect with the following read-only commands in Windows PowerShell 5.1. Review the authenticated identity, active roles, strict SQL mode, revision, and grant scopes. Use the previously provisioned accounts and private password prompts.

```powershell
$mysqlBin = 'C:\Program Files\MySQL\MySQL Server 26.10\bin'
$mysql = Join-Path $mysqlBin 'mysql.exe'
$local = @('--protocol=TCP', '--host=127.0.0.1', '--port=3306', '--password')
$inspect = 'SELECT DATABASE(), CURRENT_USER(), CURRENT_ROLE(), @@SESSION.sql_mode; SELECT version_num FROM alembic_version; SHOW GRANTS; SHOW CREATE TABLE donations;'
& $mysql @local --user=foodbridge_test --database=foodbridge_test "--execute=$inspect"
if ($LASTEXITCODE -ne 0) { throw 'Disposable privilege inspection failed.' }
& $mysql @local --user=foodbridge_migrate --database=foodbridge_dev "--execute=$inspect"
if ($LASTEXITCODE -ne 0) { throw 'Development privilege inspection failed.' }
```

Run the integration suite serially in native PowerShell against the guarded, empty disposable schema. The migration fixture verifies older revisions, seeded microsecond data, SQL null storage, rejection of a known invalid interval, downgrade refusal while nulls exist, and downgrade/re-upgrade with values intact. Run the following only after confirming the test account has the scoped privilege.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$python = '.\.venv\Scripts\python.exe'
& $python -m pytest -x --tb=short
if ($LASTEXITCODE -ne 0) { throw 'Regression failed. Keep development at 0005.' }
& $python -m alembic -x target=test current --check-heads
if ($LASTEXITCODE -ne 0) { throw 'Disposable schema did not reach 0006.' }
& $python -m alembic -x target=test check
if ($LASTEXITCODE -ne 0) { throw 'Disposable schema differs from the ORM.' }
```

## Development backup and migration after approval

This section records the procedure used for the accepted upgrade, with the backup commands corrected below. The migration has already been applied to the current development schema.

Stop Uvicorn and all development writers, including device sessions, before taking the backup. Keep them stopped through the preservation checks. Use the same PowerShell window as the read-only inspection. Review the backup directory ACL and continue only if access is restricted to authorized local operators. Stop if any identity, revision, grant, definition, or backup check differs from the approved baseline.

```powershell
$repo = 'C:\Users\amitg\Projects\FoodBridge'
$backupDir = (Resolve-Path -LiteralPath (Read-Host 'Existing protected backup directory outside the repository') -ErrorAction Stop).ProviderPath
if ($backupDir -ieq $repo -or $backupDir.StartsWith($repo + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'The backup directory must be outside the repository.'
}
Get-Acl -LiteralPath $backupDir | Format-List Owner, AccessToString
if ((Read-Host 'Type ACL OK after reviewing access') -cne 'ACL OK') { throw 'Backup ACL review required.' }

$client = $local + @('--user=foodbridge_migrate', '--database=foodbridge_dev', '--batch', '--skip-column-names', '--raw')
$identitySql = @'
SELECT DATABASE(), CURRENT_USER(), (SELECT version_num FROM alembic_version),
       (SELECT IS_NULLABLE FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'donations' AND COLUMN_NAME = 'preparation_at');
'@
$identity = & $mysql @client "--execute=$identitySql"
if ($LASTEXITCODE -ne 0 -or $identity -cne "foodbridge_dev`tfoodbridge_migrate@127.0.0.1`t0005`tNO") {
    throw 'Expected the migration account on foodbridge_dev at 0005 with NOT NULL preparation.'
}
$tables = @('audit_logs','donations','food_requests','food_safety_records','idempotency_keys','locations','organisation_members','organisations','refresh_sessions','users')
$actual = @(& $mysql @client '--execute=SHOW TABLES;')
if ($LASTEXITCODE -ne 0 -or @(Compare-Object $actual ($tables + 'alembic_version') -CaseSensitive).Count) {
    throw 'Unexpected table inventory.'
}
$run = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$backup = Join-Path $backupDir "foodbridge-dev-0005-$run.sql"
$mysqldump = Join-Path $mysqlBin 'mysqldump.exe'
$dumpArgs = @('--no-defaults') + $local + @('--user=foodbridge_migrate','--single-transaction','--quick','--no-tablespaces','--set-gtid-purged=OFF','--skip-triggers','--skip-masking-policies')
function Invoke-FoodBridgeDump {
    param([string[]]$Options, [string]$Destination, [string[]]$TableNames)
    $ErrorActionPreference = 'Continue'
    $messages = @(& $mysqldump @Options "--result-file=$Destination" foodbridge_dev @TableNames 2>&1)
    $nativeExit = $LASTEXITCODE
    $unexpected = @($messages | ForEach-Object { $_.ToString() } |
        Where-Object { $_ -notmatch '^\s*(?:Enter password:\s*)?\**\s*$' })
    if ($nativeExit -ne 0 -or $unexpected.Count -gt 0) {
        throw 'mysqldump failed or reported a diagnostic. Treat this output file as unverified.'
    }
    if ((Get-Item -LiteralPath $Destination -ErrorAction Stop).Length -eq 0) { throw 'mysqldump produced an empty file.' }
}

Invoke-FoodBridgeDump -Options $dumpArgs -Destination $backup -TableNames ($tables + 'alembic_version')
foreach ($table in ($tables + 'alembic_version')) {
    $pattern = '^CREATE TABLE ' + [char]96 + $table + [char]96
    if (-not (Select-String -LiteralPath $backup -Pattern $pattern -Quiet)) { throw "Backup is missing $table." }
}
if (-not (Select-String -LiteralPath $backup -Pattern '^-- Dump completed on ' -Quiet)) { throw 'Backup completion marker is missing.' }
$maskingColumn = '^\s*' + [char]96 + '[a-z_][a-z_0-9]*' + [char]96 + '.*\bMASKING\s+POLICY\b'
if (Select-String -LiteralPath $backup -Pattern $maskingColumn -Quiet) {
    throw 'A column references a masking policy. Stop and review application restore coverage.'
}
$hash = (Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash
$hash | Set-Content -LiteralPath "$backup.sha256" -Encoding ASCII
if ((Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash -cne (Get-Content -LiteralPath "$backup.sha256")) {
    throw 'Saved backup hash verification failed.'
}

$logical = $dumpArgs + @('--no-create-info','--skip-extended-insert','--order-by-primary','--complete-insert','--skip-comments','--skip-dump-date','--skip-add-locks','--skip-disable-keys')
$countSql = ($tables | ForEach-Object { "SELECT '$_', COUNT(*) FROM $_" }) -join ' UNION ALL '
$beforeCount = @(& $mysql @client "--execute=$countSql;")
if ($LASTEXITCODE -ne 0 -or $beforeCount.Count -ne $tables.Count) { throw 'Pre-upgrade counts failed.' }
$beforeCount | Set-Content -LiteralPath "$backup.counts" -Encoding UTF8
Invoke-FoodBridgeDump -Options $logical -Destination "$backup.before-rows" -TableNames $tables
$beforeHash = (Get-FileHash -LiteralPath "$backup.before-rows" -Algorithm SHA256).Hash
$beforeHash | Set-Content -LiteralPath "$backup.rows.sha256" -Encoding ASCII
```

After verifying the backup, counts, and saved hashes, run the approved DDL. The script scopes the credentials to the migration subprocess. Close any active PowerShell transcript before the private prompt.

```powershell
Set-Location (Join-Path $repo 'backend')
$python = '.\.venv\Scripts\python.exe'
$settings = @{ DB_HOST='127.0.0.1'; DB_PORT='3306'; DB_NAME='foodbridge_dev'; DB_USER='foodbridge_migrate' }
$saved = @{}
foreach ($name in (@($settings.Keys) + 'DB_PASSWORD')) {
    $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$secret = Read-Host 'Migration account password' -AsSecureString
try {
    foreach ($name in $settings.Keys) { [Environment]::SetEnvironmentVariable($name, $settings[$name], 'Process') }
    $env:DB_PASSWORD = [System.Net.NetworkCredential]::new('', $secret).Password
    $current = & $python -m alembic -x target=app current
    if ($LASTEXITCODE -ne 0 -or ($current -join ' ').Trim() -cne '0005') { throw 'Unexpected starting revision.' }
    & $python -m alembic -x target=app upgrade 0006
    if ($LASTEXITCODE -ne 0) { throw 'Upgrade failed. Keep writers stopped and inspect DDL status.' }
    & $python -m alembic -x target=app current --check-heads
    if ($LASTEXITCODE -ne 0) { throw 'Could not confirm development revision 0006.' }
    & $python -m alembic -x target=app check
    if ($LASTEXITCODE -ne 0) { throw 'Development schema differs from ORM metadata.' }
} finally {
    foreach ($name in $saved.Keys) { [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process') }
    $secret.Dispose()
}

$afterCount = @(& $mysql @client "--execute=$countSql;")
if ($LASTEXITCODE -ne 0 -or @(Compare-Object $beforeCount $afterCount -CaseSensitive).Count) {
    throw 'Table counts changed. Keep writers stopped.'
}
Invoke-FoodBridgeDump -Options $logical -Destination "$backup.after-rows" -TableNames $tables
if ((Get-FileHash -LiteralPath "$backup.after-rows" -Algorithm SHA256).Hash -cne (Get-Content -LiteralPath "$backup.rows.sha256")) {
    throw 'Logical row data changed. Keep writers stopped.'
}
& $mysql @client '--execute=SHOW CREATE TABLE donations;'
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the revised table.' }
```

Confirm `DATETIME(6)` with nullable preparation, the original enforced time check, existing foreign keys and indexes, and matching logical data hashes for all ten application tables. Row dumps include sensitive records. Retain them in the protected backup directory and keep them out of the repository and chat. A matching hash does not establish that a restore succeeded. Backup restorability remains untested.

If DDL fails or the marker disagrees with the table, retain the backup and keep writers stopped. Review `SHOW CREATE TABLE donations` and `alembic_version` before any retry. MySQL commits DDL independently of revision-marker writes. Use a separately reviewed forward repair for a marker mismatch. Development downgrade and automatic stamping are excluded.

After verification, restart the backend with the runtime account. Confirm health and readiness return HTTP 200 and check the organisation lookup with an existing synthetic account. Continue the [P2.4e Android runbook](P2_4_MOBILE_ACCEPTANCE.md).

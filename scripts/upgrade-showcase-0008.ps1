& {
    $ErrorActionPreference = 'Stop'
    $repo = 'C:\Users\amitg\Projects\FoodBridge'
    $backupDir = 'C:\Users\amitg\FoodBridgeBackups'
    $mysqlBin = 'C:\Program Files\MySQL\MySQL Server 26.10\bin'
    $python = Join-Path $repo 'backend\.venv\Scripts\python.exe'
    $mysqldump = Join-Path $mysqlBin 'mysqldump.exe'
    foreach ($file in @($python, $mysqldump, (Join-Path $repo 'backend\alembic\versions\0008_direct_reservations.py'))) {
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw 'A required migration tool or revision file is missing.' }
    }
    $folder = Get-Item -LiteralPath $backupDir
    if (!$folder.PSIsContainer -or ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Expected the existing protected backup directory.'
    }
    $sidType = [System.Security.Principal.SecurityIdentifier]
    $operator = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $allowed = @($operator, 'S-1-5-18', 'S-1-5-32-544')
    function Assert-ProtectedDirectory([string]$Path) {
        $acl = Get-Acl -LiteralPath $Path
        if ($acl.GetOwner($sidType).Value -notin $allowed -or
            @($acl.GetAccessRules($true, $true, $sidType) | Where-Object {
                $_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Value -notin $allowed
            }).Count -gt 0) {
            throw 'Backup directory access is broader than expected. Review the ACL.'
        }
    }
    Assert-ProtectedDirectory $backupDir
    $attempt = Join-Path $backupDir 'foodbridge-dev-0008-attempt.json'
    if (Test-Path -LiteralPath $attempt) {
        throw 'A development 0008 attempt was recorded. Review its private evidence and the current schema before any retry.'
    }
    if (Get-NetTCPConnection -State Listen | Where-Object LocalPort -eq 8000) {
        throw 'Stop the backend listening on port 8000 before migration.'
    }
    if ((Read-Host 'Stop all development writers and any terminal transcript, then type WRITERS STOPPED') -cne 'WRITERS STOPPED') {
        throw 'Migration cancelled before database access.'
    }

    # Pass the helper as code, not stdin, so mysqldump can prompt on the console.
    $source = @'
import os
import re
import subprocess
import sys
from contextlib import closing
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
from json import dumps
from pathlib import Path

import pymysql
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import DatabaseSettings
from app.core.database import build_engine
from app.models import Base

SCHEMA = "foodbridge_dev"
ACCOUNT = "foodbridge_migrate"
FROM_REVISION = "0007"
TO_REVISION = "0008"
SNAPSHOT = "pickup_snapshot"
SNAPSHOT_CHECK = "ck_donations_pickup_snapshot"
RESERVATIONS = "reservations"
TABLES = (
    "audit_logs", "donations", "food_requests", "food_safety_records",
    "idempotency_keys", "locations", "organisation_members", "organisations",
    "refresh_sessions", "users",
)
DONATION_COLUMNS = {
    "id", "donor_org_id", "location_id", "food_name", "category",
    "total_servings", "reserved_servings", "completed_servings", "preparation_at",
    "collection_deadline", "lifecycle", "created_at", "updated_at", "listing_kind",
}
ALL_TABLES = set(TABLES) | {"alembic_version"}
NEEDED_GRANTS = {
    **dict.fromkeys(ALL_TABLES, {"SELECT"}),
    "alembic_version": {"SELECT", "UPDATE"},
    "donations": {"SELECT", "ALTER", "CREATE", "INSERT", "REFERENCES"},
    "organisations": {"SELECT", "REFERENCES"},
    RESERVATIONS: {"SELECT", "CREATE"},
}
TICK = chr(96)
FOOD_REQUEST_DUMP_COLUMNS = (
    "id recipient_org_id location_id requested_servings capacity_servings "
    "reserved_servings completed_servings urgency accepted_categories supported_storage "
    "excluded_allergens availability_start availability_end max_distance_km lifecycle "
    "created_at updated_at"
).split()
DUMP_IDENTIFIER = rb"\x60([a-z][a-z0-9_]*)\x60"
DUMP_VALUE = rb"(?:NULL|0x[0-9a-fA-F]+|[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|'(?:[^'\\\r\n]|\\[^\r\n]|'')*')"
DUMP_INSERT = re.compile(
    rb"INSERT INTO " + DUMP_IDENTIFIER + rb"(?: \((?P<columns>\x60[a-z][a-z0-9_]*\x60"
    rb"(?:, *\x60[a-z][a-z0-9_]*\x60)*)\))? VALUES "
    rb"\((?P<values>" + DUMP_VALUE + rb"(?:, *" + DUMP_VALUE + rb")*)\);"
)


class MigrationStop(Exception):
    pass


def require(condition, message):
    if not condition:
        raise MigrationStop(message)


def identifier(name):
    require(re.fullmatch(r"[a-z][a-z0-9_]*", name), "Unexpected SQL identifier.")
    return f"{TICK}{name}{TICK}"


def encode(value):
    if isinstance(value, bytes):
        return {"bytes": value.hex()}
    if isinstance(value, (date, datetime, time)):
        return {type(value).__name__: value.isoformat()}
    if isinstance(value, (Decimal, timedelta)):
        return {type(value).__name__: str(value)}
    raise TypeError("Unexpected MySQL value type in row snapshot.")


def json_line(value):
    return dumps(value, default=encode, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n"


def validate_grants(grants, partial_revokes):
    database_scope = SCHEMA if partial_revokes else SCHEMA.replace("_", r"\_")
    schema_grants, table_grants = set(), {}
    for grant in grants:
        match = re.match(r"GRANT ([A-Z ,_]+) ON `([^`]+)`\.(\*|`[a-z_]+`) TO ", grant)
        if not match:
            continue
        privileges, schema, resource = match.groups()
        privileges = set(privileges.split(", "))
        if schema == database_scope and resource == "*":
            schema_grants.update(privileges)
        elif schema == SCHEMA and resource != "*":
            table_grants.setdefault(resource.strip(TICK), set()).update(privileges)
    for table, required in sorted(NEEDED_GRANTS.items()):
        available = schema_grants | table_grants.get(table, set())
        missing = required - available
        require(not missing, f"Required dedicated grant missing for {table}: {', '.join(sorted(missing))}.")


def include_0007_object(obj, name, kind, reflected, compare_to):
    if kind == "table":
        return name != RESERVATIONS
    return not (name == SNAPSHOT and kind == "column" and obj.table.name == "donations")


def verify_0007_metadata(password):
    settings = DatabaseSettings(
        host="127.0.0.1", port=3306, name=SCHEMA, user=ACCOUNT, password=password, _env_file=None,
    )
    engine = build_engine(settings)
    try:
        with engine.connect() as connection:
            require(connection.exec_driver_sql("SELECT DATABASE(), CURRENT_USER()").one() ==
                    (SCHEMA, f"{ACCOUNT}@127.0.0.1"), "Wrong authenticated target for schema review.")
            context = MigrationContext.configure(connection, opts={"include_object": include_0007_object})
            require(not compare_metadata(context, Base.metadata), "Existing schema differs from the expected 0007 metadata.")
    finally:
        engine.dispose()


def verify_checks(cursor, post):
    expected = {
        (table.name, constraint.name, "YES")
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
        and (post or (table.name != RESERVATIONS and constraint.name != SNAPSHOT_CHECK))
    }
    cursor.execute("SELECT TABLE_NAME, CONSTRAINT_NAME, ENFORCED FROM information_schema.TABLE_CONSTRAINTS "
                   "WHERE TABLE_SCHEMA = DATABASE() AND CONSTRAINT_TYPE = 'CHECK'")
    require(set(cursor.fetchall()) == expected, "Unexpected CHECK constraints or enforcement.")


def original_donation_ddl(ddl, post):
    lines = ddl.splitlines()
    require(len(lines) >= 3 and lines[0] == "CREATE TABLE `donations` (" and lines[-1].startswith(") ENGINE=InnoDB"),
            "Unexpected donation table definition format.")
    prefixes = (f"`{SNAPSHOT}` ", f"CONSTRAINT `{SNAPSHOT_CHECK}` ")
    original, added = [], []
    for line in lines[1:-1]:
        entry = line.strip().removesuffix(",")
        (added if entry.startswith(prefixes) else original).append(entry)
    require(len(added) == (2 if post else 0) and (not post or all(
        sum(entry.startswith(prefix) for entry in added) == 1 for prefix in prefixes
    )), "Unexpected donation DDL for pickup_snapshot.")
    return lines[0], sorted(original), lines[-1]


def snapshot(revision, folder, label, password, original=None):
    post = revision == TO_REVISION
    with closing(pymysql.connect(
        host="127.0.0.1", port=3306, user=ACCOUNT, password=password,
        database=SCHEMA, charset="utf8mb4", connect_timeout=5, read_timeout=20, write_timeout=20,
    )) as connection, connection.cursor() as cursor:
        cursor.execute("SET SESSION time_zone = '+00:00'")
        cursor.execute("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cursor.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        cursor.execute("SELECT DATABASE(), CURRENT_USER(), @@SESSION.sql_mode, @@SESSION.foreign_key_checks, CURRENT_ROLE(), @@GLOBAL.partial_revokes")
        schema, account, modes, foreign_keys, role, partial_revokes = cursor.fetchone()
        require((schema, account) == (SCHEMA, f"{ACCOUNT}@127.0.0.1"), "Wrong authenticated target.")
        require({"STRICT_TRANS_TABLES", "STRICT_ALL_TABLES"}.intersection(modes.split(",")), "Expected strict SQL mode.")
        require(foreign_keys == 1 and role == "NONE", "Expected foreign keys enabled and no active roles.")
        cursor.execute("SHOW GRANTS")
        validate_grants([row[0] for row in cursor.fetchall()], partial_revokes)
        cursor.execute("SELECT version_num FROM alembic_version")
        require(cursor.fetchall() == ((revision,),), f"Expected development at {revision}.")
        cursor.execute("SELECT TABLE_NAME, TABLE_TYPE, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()")
        tables = cursor.fetchall()
        expected_tables = ALL_TABLES | ({RESERVATIONS} if post else set())
        require({row[0] for row in tables} == expected_tables and all(row[1:] == ("BASE TABLE", "InnoDB") for row in tables),
                "Unexpected table inventory or engine. Inspect for partial revision 0008 before trying again.")
        verify_checks(cursor, post)
        cursor.execute("SHOW FULL COLUMNS FROM donations")
        donation_schema = cursor.fetchall()
        old_columns = tuple(row[0] for row in donation_schema if row[0] != SNAPSHOT)
        require(set(old_columns) == DONATION_COLUMNS, "Unexpected revision 0007 donation columns.")
        kind = next(row for row in donation_schema if row[0] == "listing_kind")
        require(kind[1:4] == ("varchar(9)", "utf8mb4_0900_bin", "NO") and kind[5] == "DECLARED", "Unexpected listing_kind definition.")
        snapshot_columns = [row for row in donation_schema if row[0] == SNAPSHOT]
        if post:
            require(len(snapshot_columns) == 1 and snapshot_columns[0][1:4] == ("json", None, "YES")
                    and snapshot_columns[0][5] is None, "Unexpected pickup_snapshot definition.")
            require(old_columns == original, "The original donation column order changed.")
            cursor.execute("SELECT COUNT(*) FROM reservations")
            require(cursor.fetchone() == (0,), "The reservations table must start empty.")
            cursor.execute("SELECT COUNT(*) FROM donations WHERE pickup_snapshot IS NOT NULL")
            require(cursor.fetchone() == (0,), "Pre-existing donations must keep null pickup snapshots.")
        else:
            require(not snapshot_columns, "pickup_snapshot already exists at 0007. Inspect partial DDL before retrying.")
        cursor.execute("SELECT listing_kind, COUNT(*) FROM donations GROUP BY listing_kind ORDER BY listing_kind")
        listing_kinds = dict(cursor.fetchall())
        require(set(listing_kinds) <= {"DECLARED", "SYNTHETIC"}, "Unexpected listing classification.")

        counts, digests, definitions, projections = {}, {}, {}, {}
        for table in TABLES:
            columns = ", ".join(map(identifier, old_columns)) if table == "donations" else "*"
            name = identifier(table)
            cursor.execute(f"SELECT {columns} FROM {name} ORDER BY id")
            names = tuple(field[0] for field in cursor.description)
            require(table != "donations" or names == old_columns, "Unexpected donation projection.")
            projections[table] = names
            digest = sha256(json_line(names).encode("ascii"))
            rows = cursor.fetchall()
            counts[table] = len(rows)
            for row in rows:
                digest.update(json_line(row).encode("ascii"))
            digests[table] = digest.hexdigest()
            cursor.execute(f"SHOW CREATE TABLE {name}")
            ddl = cursor.fetchone()[1]
            if table == "donations":
                ddl = json_line(original_donation_ddl(ddl, post))
            definitions[table] = sha256(ddl.encode("utf-8")).hexdigest()
        original_schema = tuple(row[:7] + row[8:] for row in donation_schema if row[0] != SNAPSHOT)
        evidence = {
            "counts": counts, "row_hashes": digests, "ddl_hashes": definitions, "projections": projections,
            "donation_columns": original_schema, "listing_kinds": listing_kinds,
        }
        with (folder / f"{label}-checks.json").open("x", encoding="ascii") as output:
            output.write(json_line(evidence))
        return old_columns, evidence


def validate_backup(data, expected_counts, projections):
    tables = re.findall(rb"^CREATE TABLE \x60(\w+)\x60 ", data, re.M)
    require(len(tables) == len(ALL_TABLES) and set(tables) == {name.encode() for name in ALL_TABLES}, "Backup table definitions are incomplete.")
    require(re.search(rb"^-- Dump completed on [^\r\n]+\s*\Z", data, re.M), "Backup completion marker is missing.")
    require(not re.search(rb"^\s*\x60\w+\x60[^\r\n]*\bMASKING\s+POLICY\b", data, re.I | re.M), "An application column refers to a masking policy.")
    rows = {name: 0 for name in ALL_TABLES}
    for line in data.split(b"\n"):
        if not re.match(rb"[ \t]*INSERT\b", line, re.I):
            continue
        insert = DUMP_INSERT.fullmatch(line.removesuffix(b"\r"))
        require(insert is not None, "An INSERT statement is incomplete or has an unexpected format.")
        name = insert[1].decode("ascii")
        require(name in rows, "Unexpected table in the backup data.")
        columns = insert["columns"]
        values = insert["values"]
        # MySQL 26.10 lists writable columns when it omits generated open_slot.
        if name == "food_requests":
            require(columns is not None, "Backup food_requests INSERT is missing its writable column list.")
            names = [column.decode("ascii") for column in re.findall(DUMP_IDENTIFIER, columns)]
            require(names == FOOD_REQUEST_DUMP_COLUMNS, "Backup food_requests INSERT has unexpected columns.")
            width = len(names)
        else:
            require(columns is None, "Unexpected explicit column list in backup data.")
            width = 1 if name == "alembic_version" else len(projections[name])
        require(len(re.findall(DUMP_VALUE, values)) == width, "Backup INSERT has an incorrect value count.")
        if name == "alembic_version":
            require(values == b"'0007'", "Backup revision marker must be 0007.")
        rows[name] += 1
    require(rows == expected_counts | {"alembic_version": 1}, "Backup row counts do not match the database.")


def verify_backup_hash(path, saved):
    require(sha256(path.read_bytes()).hexdigest() == saved.read_text(encoding="ascii").strip(),
            "Saved backup SHA-256 verification failed.")


def backup(folder, dump_exe, evidence, child_env):
    path = folder / f"foodbridge-dev-{FROM_REVISION}.sql"
    require(not path.exists(), "Backup output already exists.")
    print("Enter the migration account password again for mysqldump. The prompt may be hidden.", flush=True)
    result = subprocess.run([
        dump_exe, "--no-defaults", "--no-login-paths", "--protocol=TCP", "--host=127.0.0.1",
        "--port=3306", f"--user={ACCOUNT}", "--password", "--default-character-set=utf8mb4",
        "--single-transaction", "--quick", "--no-tablespaces", "--set-gtid-purged=OFF",
        "--skip-triggers", "--skip-masking-policies", "--skip-column-statistics",
        "--skip-extended-insert", "--hex-blob", "--order-by-primary", f"--result-file={path}",
        SCHEMA, *TABLES, "alembic_version",
    ], env=child_env, capture_output=True, check=False)
    output = (result.stdout + result.stderr).decode("utf-8", errors="replace").splitlines()
    unexpected = [line for line in output if not re.fullmatch(r"\s*(?:(?:Enter password:\s*)?\**)\s*", line)]
    require(result.returncode == 0 and not unexpected, f"mysqldump failed or emitted a diagnostic (exit {result.returncode}). The backup is unverified.")
    data = path.read_bytes()
    validate_backup(data, evidence["counts"], evidence["projections"])
    saved = path.with_suffix(".sql.sha256")
    with saved.open("x", encoding="ascii") as output:
        output.write(sha256(data).hexdigest() + "\n")
    verify_backup_hash(path, saved)
    return path, saved


def alembic(arguments, env, expected=None):
    result = subprocess.run([sys.executable, "-m", "alembic", *arguments], env=env, capture_output=True, text=True, check=False)
    operation = next(argument for argument in arguments if argument in {"heads", "current", "upgrade", "check"})
    require(result.returncode == 0, f"Alembic {operation} failed (exit {result.returncode}).")
    if expected is not None:
        require(result.stdout.strip() == expected, "Alembic returned unexpected output.")


def record_ddl_attempt(folder):
    # Exclusive creation also prevents two concurrent invocations from reaching DDL.
    marker = folder.parent / "foodbridge-dev-0008-attempt.json"
    try:
        with marker.open("x", encoding="ascii") as output:
            output.write(json_line({"run": folder.name, "from": FROM_REVISION, "to": TO_REVISION}))
            output.flush()
            os.fsync(output.fileno())
    except FileExistsError:
        raise MigrationStop("A development 0008 attempt already exists. Review the schema and private evidence before retrying.") from None


def main():
    folder = Path(sys.argv[1])
    dump_exe = sys.argv[2]
    password = os.environ.pop("FOODBRIDGE_MIGRATION_PASSWORD")
    child_env = os.environ.copy()
    child_env.pop("MYSQL_PWD", None)
    child_env.pop("DB_PASSWORD", None)
    migration_env = child_env | {
        "DB_HOST": "127.0.0.1", "DB_PORT": "3306", "DB_NAME": SCHEMA,
        "DB_USER": ACCOUNT, "DB_PASSWORD": password,
    }
    alembic(["heads"], child_env, f"{TO_REVISION} (head)")
    columns, before = snapshot(FROM_REVISION, folder, "before", password)
    verify_0007_metadata(password)
    dump, saved = backup(folder, dump_exe, before, child_env)
    print(f"Verified backup and saved SHA-256: {dump.name}", flush=True)
    _, confirmed = snapshot(FROM_REVISION, folder, "pre-ddl", password)
    require(confirmed == before, "Database changed during backup. No migration was run.")
    verify_backup_hash(dump, saved)
    alembic(["-x", "target=app", "current"], migration_env, FROM_REVISION)
    record_ddl_attempt(folder)
    alembic(["-x", "target=app", "upgrade", TO_REVISION], migration_env)
    alembic(["-x", "target=app", "current", "--check-heads"], migration_env, f"{TO_REVISION} (head)")
    alembic(["-x", "target=app", "check"], migration_env, "No new upgrade operations detected.")
    _, after = snapshot(TO_REVISION, folder, "after", password, original=columns)
    require(after == before, "An original column, row count, row value, or other table definition changed.")
    with (folder / "0008-verified.json").open("x", encoding="ascii") as output:
        output.write(json_line({"revision": TO_REVISION, "preserved_rows": sum(after["counts"].values())}))
    print(f"Verified 0008 (head), no Alembic schema differences, and {sum(after['counts'].values())} preserved rows across {len(TABLES)} tables.")
    for name, count in after["counts"].items():
        print(f"  {name}: {count}")
    print("Reservations is empty. All existing pickup snapshots are null and listing classifications are preserved.")


if __name__ == "__main__":
    try:
        main()
    except MigrationStop as failure:
        print(f"STOP: {failure} Keep writers stopped and inspect the revision before any retry.", file=sys.stderr)
        sys.exit(1)
    except (OSError, RuntimeError, TypeError, ValueError, pymysql.MySQLError, SQLAlchemyError) as failure:
        print(f"STOP: {type(failure).__name__}. Keep writers stopped and inspect the revision before any retry.", file=sys.stderr)
        sys.exit(1)
'@
    $runDir = Join-Path $backupDir ('upgrade-0008-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
    [void](New-Item -ItemType Directory -Path $runDir)
    Assert-ProtectedDirectory $runDir
    $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($source))
    $bootstrap = 'import base64,sys; exec(compile(base64.b64decode(sys.argv.pop(1)), ''<foodbridge-0008>'', ''exec''))'
    $secret = Read-Host 'foodbridge_migrate password' -AsSecureString
    $previous = [Environment]::GetEnvironmentVariable('FOODBRIDGE_MIGRATION_PASSWORD', 'Process')
    Push-Location (Join-Path $repo 'backend')
    try {
        $env:FOODBRIDGE_MIGRATION_PASSWORD = [Net.NetworkCredential]::new('', $secret).Password
        & $python -c $bootstrap $encoded $runDir $mysqldump
        if ($LASTEXITCODE -ne 0) { throw 'Migration verification did not complete. Keep writers stopped.' }
        Write-Host "Private backup and checks saved under $runDir"
    } finally {
        [Environment]::SetEnvironmentVariable('FOODBRIDGE_MIGRATION_PASSWORD', $previous, 'Process')
        $secret.Dispose()
        Pop-Location
    }
}

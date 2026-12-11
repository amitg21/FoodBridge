"""Inspect and verify a guarded FoodBridge development upgrade from 0009 to 0010."""

import argparse
import hashlib
import json
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from getpass import GetPassWarning, getpass
from pathlib import Path
from warnings import catch_warnings, simplefilter

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from pydantic import ValidationError
from sqlalchemy import MetaData, Table, func, inspect, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import DatabaseSettings
from app.core.database import build_engine
from app.models import Base

SCHEMA = "foodbridge_dev"
ACCOUNT = "foodbridge_migrate"
NEW_TABLES = {
    "geo_cities",
    "geo_areas",
    "geo_fixture_sites",
    "organisation_primary_locations",
    "pickup_geo_snapshots",
}
ORIGINAL_TABLES = frozenset(
    {
        "audit_logs",
        "donations",
        "food_requests",
        "food_safety_records",
        "idempotency_keys",
        "locations",
        "organisation_members",
        "organisations",
        "refresh_sessions",
        "reservation_otp_attempts",
        "reservation_otp_issuances",
        "reservations",
        "users",
    }
)
REQUIRED_GRANTS = {
    **dict.fromkeys(ORIGINAL_TABLES, {"SELECT"}),
    "alembic_version": {"SELECT", "UPDATE"},
    "locations": {"SELECT", "ALTER", "CREATE", "INSERT", "REFERENCES"},
    "donations": {"SELECT", "REFERENCES"},
    "geo_cities": {"SELECT", "CREATE", "INSERT", "REFERENCES"},
    "geo_areas": {"SELECT", "CREATE", "INSERT", "REFERENCES"},
    "geo_fixture_sites": {"SELECT", "CREATE", "INSERT", "REFERENCES"},
    "organisation_primary_locations": {"SELECT", "CREATE"},
    "pickup_geo_snapshots": {"SELECT", "CREATE"},
}
BACKUP_IDENTIFIER = rb"\x60([a-z][a-z0-9_]*)\x60"
BACKUP_VALUE = rb"(?:NULL|0x[0-9a-fA-F]+|[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|'(?:[^'\\\r\n]|\\[^\r\n]|'')*')"
BACKUP_INSERT = re.compile(
    rb"INSERT INTO " + BACKUP_IDENTIFIER + rb"(?: \((?P<columns>\x60[a-z][a-z0-9_]*\x60"
    rb"(?:, *\x60[a-z][a-z0-9_]*\x60)*)\))? VALUES "
    rb"\((?P<values>" + BACKUP_VALUE + rb"(?:, *" + BACKUP_VALUE + rb")*)\);"
)


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def json_value(value):
    if isinstance(value, bytes):
        return {"bytes": value.hex()}
    if isinstance(value, date | datetime | time | Decimal | timedelta):
        return {type(value).__name__: str(value)}
    raise TypeError("Unsupported value in migration evidence")


def json_bytes(value):
    return (
        json.dumps(value, sort_keys=True, ensure_ascii=True, default=json_value) + "\n"
    ).encode("ascii")


def missing_grants(grants, partial_revokes, *, schema=SCHEMA, required=REQUIRED_GRANTS):
    schema_scope = schema if partial_revokes else schema.replace("_", r"\_")
    database_grants = set()
    table_grants = {}
    for grant in grants:
        parsed = re.match(r"GRANT ([A-Z ,_]+) ON `([^`]+)`\.(\*|`[a-z_]+`) TO ", grant)
        if parsed is None:
            continue
        privileges, granted_schema, resource = parsed.groups()
        privileges = set(privileges.split(", "))
        if granted_schema == schema_scope and resource == "*":
            database_grants.update(privileges)
        elif granted_schema == schema and resource != "*":
            table_grants.setdefault(resource.strip("`"), set()).update(privileges)
    return {
        table: sorted(missing)
        for table, needed in sorted(required.items())
        if (missing := needed - (database_grants | table_grants.get(table, set())))
    }


def authenticate(connection):
    schema, user, role, revokes, version = connection.exec_driver_sql(
        "SELECT DATABASE(), CURRENT_USER(), CURRENT_ROLE(), @@GLOBAL.partial_revokes, VERSION()"
    ).one()
    require(
        (schema, user, role) == (SCHEMA, f"{ACCOUNT}@127.0.0.1", "NONE"),
        "Unexpected authenticated schema, account or role.",
    )
    return revokes, version


def snapshot(connection, revision, original=None):
    marker = (
        connection.exec_driver_sql("SELECT version_num FROM alembic_version")
        .scalars()
        .all()
    )
    require(
        marker == [revision], f"Expected exactly one revision marker at {revision}."
    )
    inspector = inspect(connection)
    expected = (
        ORIGINAL_TABLES
        | {"alembic_version"}
        | (NEW_TABLES if revision == "0010" else set())
    )
    require(
        set(inspector.get_table_names()) == expected,
        "Unexpected tables. Review the database before applying or retrying.",
    )
    metadata = MetaData()
    result = {}
    for name in sorted(ORIGINAL_TABLES):
        table = Table(name, metadata, autoload_with=connection, resolve_fks=False)
        if original is None:
            names = list(table.columns.keys())
            writable = [
                column.name for column in table.columns if column.computed is None
            ]
        else:
            names = original[name]["columns"]
            writable = original[name]["writable"]
            require(
                set(names).issubset(table.columns.keys()),
                f"Original columns missing from {name}.",
            )
        key = list(table.primary_key.columns.keys())
        require(
            key and set(key).issubset(names),
            f"Cannot order {name} by its original primary key.",
        )
        columns = [table.c[name] for name in names]
        types = [
            [
                column.name,
                str(column.type.compile(dialect=connection.dialect)),
                column.nullable,
            ]
            for column in columns
        ]
        digest = hashlib.sha256(json_bytes([types, key]))
        count = 0
        for row in connection.execute(
            select(*columns).order_by(*(table.c[item] for item in key))
        ):
            digest.update(json_bytes(list(row)))
            count += 1
        result[name] = {
            "columns": names,
            "writable": writable,
            "key": key,
            "types": types,
            "count": count,
            "sha256": digest.hexdigest(),
        }
    return result


def verify_backup(path, original):
    data = path.read_bytes()
    expected_counts = {name: row["count"] for name, row in original.items()} | {
        "alembic_version": 1
    }
    definitions = re.findall(rb"^CREATE TABLE \x60(\w+)\x60 ", data, re.M)
    require(
        len(definitions) == len(expected_counts)
        and set(definitions) == {key.encode() for key in expected_counts},
        "Backup table definitions are incomplete.",
    )
    require(
        re.search(rb"^-- Dump completed on [^\r\n]+\s*\Z", data, re.M),
        "Backup completion marker is missing.",
    )
    counts = dict.fromkeys(expected_counts, 0)
    for line in (item.removesuffix(b"\r") for item in data.split(b"\n")):
        if not re.match(rb"[ \t]*INSERT\b", line, re.I):
            continue
        insert = BACKUP_INSERT.fullmatch(line)
        require(insert is not None, "Backup contains an incomplete INSERT.")
        name = insert[1].decode("ascii")
        require(name in counts, "Backup contains an unexpected table.")
        values = insert["values"]
        writable = (
            ["version_num"] if name == "alembic_version" else original[name]["writable"]
        )
        if insert["columns"] is not None:
            require(
                [
                    item.decode()
                    for item in re.findall(BACKUP_IDENTIFIER, insert["columns"])
                ]
                == writable,
                "Backup INSERT names do not match the original writable columns.",
            )
        elif name != "alembic_version":
            require(
                writable == original[name]["columns"],
                "Backup INSERT omits a required writable-column list.",
            )
        require(
            len(re.findall(BACKUP_VALUE, values)) == len(writable),
            "Backup INSERT has an incorrect width.",
        )
        if name == "alembic_version":
            require(values == b"'0009'", "Backup revision marker is not 0009.")
        counts[name] += 1
    require(
        counts == expected_counts,
        "Backup row counts do not match the original snapshot.",
    )
    return hashlib.sha256(data).hexdigest()


def verify_new_tables(connection):
    expected = {
        "geo_cities": 2,
        "geo_areas": 5,
        "geo_fixture_sites": 10,
        "organisation_primary_locations": 0,
        "pickup_geo_snapshots": 0,
    }
    for name, count in expected.items():
        table = Base.metadata.tables[name]
        require(
            connection.scalar(select(func.count()).select_from(table)) == count,
            f"Unexpected row count for {name}.",
        )
    locations = Base.metadata.tables["locations"]
    mapped = (
        select(func.count())
        .select_from(locations)
        .where(
            locations.c.geo_fixture_site_id.is_not(None)
            | (locations.c.publish_coarse_area != 0)
        )
    )
    require(
        connection.scalar(mapped) == 0,
        "A pre-existing location was mapped or published.",
    )
    require(
        not compare_metadata(MigrationContext.configure(connection), Base.metadata),
        "Alembic reports schema differences.",
    )


def write_new(path, value):
    with path.open("xb") as stream:
        stream.write(json_bytes(value))


def migration_settings() -> DatabaseSettings:
    try:
        with catch_warnings():
            simplefilter("error", GetPassWarning)
            password = getpass(f"MySQL password for {ACCOUNT}: ", echo_char="*")
    except EOFError, GetPassWarning, KeyboardInterrupt:
        raise SystemExit(
            "Run the migration check in an interactive PowerShell window and enter the dedicated account password there."
        ) from None
    try:
        return DatabaseSettings(
            host="127.0.0.1",
            port=3306,
            name=SCHEMA,
            user=ACCOUNT,
            password=password,
            _env_file=None,
        )
    except ValidationError:
        raise SystemExit(
            f"Enter the saved password for {ACCOUNT}. The password must not be blank or a placeholder."
        ) from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation", choices=("inspect", "capture", "check-backup", "pre-ddl", "verify")
    )
    parser.add_argument("--folder", type=Path)
    args = parser.parse_args()
    if args.operation != "inspect" and (not args.folder or not args.folder.is_dir()):
        parser.error("An existing privately protected evidence folder is required.")
    engine = build_engine(migration_settings())
    try:
        with engine.connect() as connection:
            revokes, server = authenticate(connection)
            if args.operation == "inspect":
                grants = connection.exec_driver_sql("SHOW GRANTS").scalars().all()
                missing = missing_grants(grants, revokes)
                for name, privileges in missing.items():
                    print(f"{name}: missing {', '.join(privileges)}")
                require(
                    not missing, "Review the listed effective grants before continuing."
                )
                print(f"Verified the dedicated migration account on MySQL {server}.")
                return
            connection.rollback()
            connection.exec_driver_sql("SET SESSION time_zone = '+00:00'")
            connection.exec_driver_sql(
                "SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ"
            )
            connection.exec_driver_sql(
                "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY"
            )
            source = args.folder / "0009-before.json"
            if args.operation == "capture":
                before = snapshot(connection, "0009")
                write_new(
                    source,
                    {
                        "schema": SCHEMA,
                        "revision": "0009",
                        "server": server,
                        "tables": before,
                    },
                )
                print(
                    f"Captured {sum(row['count'] for row in before.values())} rows across {len(before)} original tables."
                )
                return
            evidence = json.loads(source.read_bytes())
            require(
                (evidence["schema"], evidence["revision"], evidence["server"])
                == (SCHEMA, "0009", server),
                "The source evidence does not match this database.",
            )
            before = evidence["tables"]
            marker = args.folder / "0010-pre-ddl.json"
            require(
                before.keys() == ORIGINAL_TABLES,
                "Original table coverage is incomplete.",
            )
            backup_digest = verify_backup(
                args.folder / "foodbridge-dev-0009.sql", before
            )
            if args.operation in {"check-backup", "pre-ddl"}:
                require(
                    snapshot(connection, "0009") == before,
                    "The database changed during backup.",
                )
                receipt = args.folder / "0009-backup.json"
                if args.operation == "check-backup":
                    write_new(receipt, {"backup_sha256": backup_digest})
                    print(
                        "Backup coverage and SHA-256 verified. Original rows still match 0009."
                    )
                    return
                require(
                    json.loads(receipt.read_bytes())["backup_sha256"] == backup_digest,
                    "Prepared backup hash changed.",
                )
                write_new(marker, {"backup_sha256": backup_digest})
                print(
                    "Backup coverage and SHA-256 verified. Original rows still match 0009."
                )
                return
            require(
                json.loads(marker.read_bytes())["backup_sha256"] == backup_digest,
                "The backup hash changed.",
            )
            require(
                snapshot(connection, "0010", before) == before,
                "An original row or column projection changed.",
            )
            verify_new_tables(connection)
            write_new(
                args.folder / "0010-verified.json",
                {
                    "revision": "0010",
                    "backup_sha256": backup_digest,
                    "preserved_counts": {
                        name: row["count"] for name, row in before.items()
                    },
                },
            )
            print(
                f"Verified 0010, clean Alembic metadata, and {sum(row['count'] for row in before.values())} original rows."
            )
    except SQLAlchemyError as error:
        mysql_args = getattr(getattr(error, "orig", None), "args", ())
        if mysql_args and mysql_args[0] == 1045:
            raise SystemExit(
                f"MySQL rejected the credentials for {ACCOUNT}@127.0.0.1."
            ) from None
        raise SystemExit(
            "Could not verify the expected local development MySQL state."
        ) from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()

"""Inspect or recover the disposable schema after the first three 0010 DDL statements."""

import argparse

from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from app.cli.showcase_geography_migration import (
    NEW_TABLES,
    ORIGINAL_TABLES,
    REQUIRED_GRANTS,
    missing_grants,
    require,
)
from app.core.config import load_test_database_settings
from app.core.database import build_engine
from app.models import Base

TEST_SCHEMA = "foodbridge_test"
CATALOG_PARENTS = {
    "geo_fixture_sites": ("area_id", "geo_areas"),
    "geo_areas": ("city_id", "geo_cities"),
    "geo_cities": None,
}
TEST_GRANTS = REQUIRED_GRANTS | {
    table: REQUIRED_GRANTS[table] | {"DROP"} for table in NEW_TABLES
}


def authenticate_test(connection):
    schema, account, role, fk_checks, partial_revokes = connection.exec_driver_sql(
        "SELECT DATABASE(), CURRENT_USER(), CURRENT_ROLE(), "
        "@@SESSION.foreign_key_checks, @@GLOBAL.partial_revokes"
    ).one()
    require(
        (schema, account, role, fk_checks)
        == (TEST_SCHEMA, f"{TEST_SCHEMA}@127.0.0.1", "NONE", 1),
        "Expected the dedicated disposable MySQL account with foreign keys enabled.",
    )
    return partial_revokes


def check_grants(connection, partial_revokes):
    grants = connection.exec_driver_sql("SHOW GRANTS").scalars().all()
    missing = missing_grants(
        grants, partial_revokes, schema=TEST_SCHEMA, required=TEST_GRANTS
    )
    if missing:
        details = "\n".join(
            f"{table}: missing {', '.join(gaps)}" for table, gaps in missing.items()
        )
        raise SystemExit(
            f"Disposable MySQL grants need review before revision 0010:\n{details}"
        )


def require_test_grants(connection):
    check_grants(connection, authenticate_test(connection))


def inspect_residue(connection):
    revisions = (
        connection.exec_driver_sql("SELECT version_num FROM alembic_version")
        .scalars()
        .all()
    )
    require(
        revisions == ["0009"],
        "Expected exactly one disposable revision marker at 0009.",
    )
    inspector = inspect(connection)
    original = ORIGINAL_TABLES | {"alembic_version"}
    present = set(inspector.get_table_names())
    require(
        present in (original, original | CATALOG_PARENTS.keys()),
        "Unexpected tables. This recovery covers only the three early catalog tables.",
    )
    location_columns = set(Base.metadata.tables["locations"].columns.keys())
    require(
        {column["name"] for column in inspector.get_columns("locations")}
        == location_columns - {"geo_fixture_site_id", "publish_coarse_area"}
        and not {index["name"] for index in inspector.get_indexes("locations")}
        & {"uq_locations_org_id", "ix_locations_geo_site"}
        and all(
            key["referred_table"] not in CATALOG_PARENTS
            for key in inspector.get_foreign_keys("locations")
        ),
        "Locations already contains geography changes. Inspect the schema before continuing.",
    )
    if present == original:
        return False
    for name, parent in CATALOG_PARENTS.items():
        table = Base.metadata.tables[name]
        expected_keys = (
            [([parent[0]], TEST_SCHEMA, parent[1], ["id"])] if parent else []
        )
        keys = [
            (
                key["constrained_columns"],
                key.get("referred_schema") or TEST_SCHEMA,
                key["referred_table"],
                key["referred_columns"],
            )
            for key in inspector.get_foreign_keys(name)
        ]
        require(
            inspector.get_table_options(name).get("mysql_engine") == "InnoDB"
            and {column["name"] for column in inspector.get_columns(name)}
            == set(table.columns.keys())
            and inspector.get_pk_constraint(name)["constrained_columns"] == ["id"]
            and keys == expected_keys,
            f"Unexpected definition for {name}.",
        )
        require(
            connection.exec_driver_sql(f"SELECT 1 FROM `{name}` LIMIT 1").first()
            is None,
            f"{name} contains data. Recovery stopped.",
        )
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Remove the confirmed empty disposable catalog tables.",
    )
    args = parser.parse_args()
    try:
        settings = load_test_database_settings()
    except OSError, ValueError:
        raise SystemExit(
            "Expected configured TEST_DB_* values for the disposable account."
        ) from None
    require(
        settings.port == 3306, "Expected the disposable MySQL account on port 3306."
    )
    engine = build_engine(settings)
    try:
        with engine.connect() as connection:
            partial_revokes = authenticate_test(connection)
            has_residue = inspect_residue(connection)
            if has_residue:
                print(
                    "Confirmed 0009 and three empty catalog tables in foodbridge_test."
                )
            else:
                print("Disposable schema is already at 0009 without catalog residue.")
            check_grants(connection, partial_revokes)
            if not args.apply or not has_residue:
                return
            connection.exec_driver_sql(
                "DROP TABLE `foodbridge_test`.`geo_fixture_sites`, "
                "`foodbridge_test`.`geo_areas`, `foodbridge_test`.`geo_cities`"
            )
            require(
                not inspect_residue(connection),
                "Catalog residue remains. Inspect the disposable schema.",
            )
            print(
                "Removed three empty catalog tables. Disposable revision 0009 is intact."
            )
    except SQLAlchemyError as error:
        mysql_args = getattr(getattr(error, "orig", None), "args", ())
        code = (
            mysql_args[0]
            if mysql_args and isinstance(mysql_args[0], int)
            else "unknown"
        )
        raise SystemExit(
            f"Disposable MySQL recovery did not complete (MySQL error {code})."
        ) from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()

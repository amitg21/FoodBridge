from unittest.mock import Mock

import pytest

from app.cli import recover_test_geography as recovery
from app.models import Base


def test_test_grant_preflight_reports_missing_table_alter():
    connection = Mock()
    identity = connection.exec_driver_sql.return_value
    identity.one.return_value = (
        "foodbridge_test",
        "foodbridge_test@127.0.0.1",
        "NONE",
        1,
        0,
    )
    identity.scalars.return_value.all.return_value = [
        r"GRANT SELECT, INSERT, UPDATE, CREATE, DROP, REFERENCES ON `foodbridge\_test`.* TO 'foodbridge_test'@'127.0.0.1'",
        "GRANT ALTER ON `foodbridge_dev`.`locations` TO 'foodbridge_test'@'127.0.0.1'",
    ]
    with pytest.raises(SystemExit, match="locations: missing ALTER"):
        recovery.require_test_grants(connection)


def test_recovery_rejects_a_different_database_before_inspection():
    connection = Mock()
    connection.exec_driver_sql.return_value.one.return_value = (
        "foodbridge_dev",
        "foodbridge_test@127.0.0.1",
        "NONE",
        1,
        0,
    )
    with pytest.raises(SystemExit, match="dedicated disposable"):
        recovery.authenticate_test(connection)
    assert connection.exec_driver_sql.call_count == 1


@pytest.mark.parametrize("dirty", [False, True])
def test_inspection_requires_empty_catalog_tables(monkeypatch, dirty):
    connection = Mock()
    reflection = Mock()
    monkeypatch.setattr(recovery, "inspect", lambda _: reflection)
    reflection.get_table_names.return_value = [
        *recovery.ORIGINAL_TABLES,
        "alembic_version",
        *recovery.CATALOG_PARENTS,
    ]
    reflection.get_table_options.return_value = {"mysql_engine": "InnoDB"}
    reflection.get_indexes.return_value = []
    reflection.get_pk_constraint.return_value = {"constrained_columns": ["id"]}

    def columns(table):
        names = set(Base.metadata.tables[table].columns.keys())
        if table == "locations":
            names -= {"geo_fixture_site_id", "publish_coarse_area"}
        return [{"name": name} for name in names]

    def foreign_keys(table):
        parent = recovery.CATALOG_PARENTS.get(table)
        return (
            []
            if parent is None
            else [
                {
                    "constrained_columns": [parent[0]],
                    "referred_schema": None,
                    "referred_table": parent[1],
                    "referred_columns": ["id"],
                }
            ]
        )

    reflection.get_columns.side_effect = columns
    reflection.get_foreign_keys.side_effect = foreign_keys
    connection.exec_driver_sql.return_value.scalars.return_value.all.return_value = [
        "0009"
    ]
    connection.exec_driver_sql.return_value.first.return_value = (1,) if dirty else None
    if dirty:
        with pytest.raises(SystemExit, match="contains data"):
            recovery.inspect_residue(connection)
    else:
        assert recovery.inspect_residue(connection) is True
    assert all(
        call.args[0].startswith("SELECT ")
        for call in connection.exec_driver_sql.call_args_list
    )

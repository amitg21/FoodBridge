from argparse import Namespace
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from re import sub
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import (
    CheckConstraint,
    Delete,
    MetaData,
    Table,
    UniqueConstraint,
    delete,
    func,
    insert,
    inspect,
    select,
    text,
)
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from alembic import command
from app.cli.recover_test_geography import require_test_grants
from app.core.config import DatabaseSettings, load_test_database_settings
from app.core.database import Database
from app.main import app
from app.models import (
    AuditLog,
    Base,
    Location,
    Organisation,
    OrganisationMember,
    RefreshSession,
    User,
)

pytestmark = pytest.mark.mysql
IDENTITY_TABLES_0002 = {
    "audit_logs",
    "locations",
    "organisation_members",
    "organisations",
    "refresh_sessions",
    "users",
}
IDENTITY_TABLES = IDENTITY_TABLES_0002 | {"idempotency_keys"}
SUPPLY_DEMAND_TABLES = {"donations", "food_safety_records", "food_requests"}
OTP_TABLES = {"reservation_otp_issuances", "reservation_otp_attempts"}
CATALOG_ROWS = {"geo_cities": 2, "geo_areas": 5, "geo_fixture_sites": 10}
GEO_TABLES = set(CATALOG_ROWS) | {
    "organisation_primary_locations",
    "pickup_geo_snapshots",
}
TABLES_BY_REVISION = {
    "0001": set(),
    "0002": IDENTITY_TABLES_0002,
    "0003": IDENTITY_TABLES,
    "0004": IDENTITY_TABLES,
    "0005": IDENTITY_TABLES | SUPPLY_DEMAND_TABLES,
    "0006": IDENTITY_TABLES | SUPPLY_DEMAND_TABLES,
    "0007": IDENTITY_TABLES | SUPPLY_DEMAND_TABLES,
    "0008": IDENTITY_TABLES | SUPPLY_DEMAND_TABLES | {"reservations"},
    "0009": IDENTITY_TABLES | SUPPLY_DEMAND_TABLES | {"reservations"} | OTP_TABLES,
    "0010": IDENTITY_TABLES
    | SUPPLY_DEMAND_TABLES
    | {"reservations"}
    | OTP_TABLES
    | GEO_TABLES,
}
TABLES_BY_REVISION["0011"] = TABLES_BY_REVISION["0010"]
TABLES_BY_REVISION["0012"] = TABLES_BY_REVISION["0011"]
TABLES_BY_REVISION["0013"] = TABLES_BY_REVISION["0012"]
VERSION_TABLE = "alembic_version"
EXPIRES = datetime(2035, 1, 1)


def test_app_account_authentication_and_readiness(configured_auth_secret: None) -> None:
    try:
        settings = DatabaseSettings()
    except ValueError, OSError:
        pytest.fail(
            "Configure DB_* in the root .env as described in README.md.", pytrace=False
        )

    assert (settings.host, settings.port, settings.name, settings.user) == (
        "127.0.0.1",
        3306,
        "foodbridge_dev",
        "foodbridge_app",
    )
    database = Database(settings)
    try:
        with database.engine.connect() as connection:
            try:
                (
                    server_version,
                    schema,
                    account,
                    charset,
                    engine,
                    role,
                    partial_revokes,
                ) = connection.exec_driver_sql(
                    "SELECT VERSION(), DATABASE(), CURRENT_USER(), "
                    "@@character_set_database, @@default_storage_engine, "
                    "CURRENT_ROLE(), @@GLOBAL.partial_revokes"
                ).one()
                grants = set(connection.exec_driver_sql("SHOW GRANTS").scalars())
            except SQLAlchemyError:
                pytest.fail(
                    "The dedicated app account could not query local MySQL.",
                    pytrace=False,
                )
        assert server_version
        assert (schema, account, charset, engine.lower(), role) == (
            "foodbridge_dev",
            "foodbridge_app@127.0.0.1",
            "utf8mb4",
            "innodb",
            "NONE",
        )
        scope = "foodbridge_dev" if partial_revokes else r"foodbridge\_dev"
        grantee = "`foodbridge_app`@`127.0.0.1`"
        assert grants == {
            f"GRANT USAGE ON *.* TO {grantee}",
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON `{scope}`.* TO {grantee}",
        }
        assert database.engine.pool.checkedout() == 0
    finally:
        database.engine.dispose()

    with TestClient(app) as client:
        assert client.get("/api/v1/health").json() == {"status": "ok"}
        response = client.get("/api/v1/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


def migration_config(*arguments: str) -> Config:
    return Config(
        str(Path(__file__).resolve().parents[1] / "alembic.ini"),
        cmd_opts=Namespace(x=list(arguments)),
    )


def reflect_revision(connection: Connection, names: Iterable[str]) -> dict[str, Table]:
    metadata = MetaData()
    return {
        name: Table(name, metadata, autoload_with=connection, resolve_fks=False)
        for name in sorted(names)
    }


def snapshot_rows(database: Database, tables: dict[str, Table]):
    with database.engine.connect() as connection:
        return {
            name: connection.execute(select(table).order_by(table.c.id)).all()
            for name, table in tables.items()
        }


@contextmanager
def cleanup_migration_fixture(
    database: Database, *statements: Delete
) -> Iterator[None]:
    failure = None
    try:
        yield
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            with database.engine.begin() as connection:
                for statement in statements:
                    connection.execute(statement)
        except Exception as cleanup_error:
            if failure is None:
                raise
            failure.add_note(f"Disposable fixture cleanup also failed: {cleanup_error}")


def test_development_migration_refuses_runtime_account(monkeypatch) -> None:
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", "3306")
    monkeypatch.setenv("DB_NAME", "foodbridge_dev")
    monkeypatch.setenv("DB_USER", "foodbridge_app")
    monkeypatch.setenv("DB_PASSWORD", "synthetic-unused")
    with pytest.raises(SystemExit, match="dedicated local migration account"):
        command.upgrade(migration_config(), "head")


@pytest.fixture(scope="module")
def migrated_database():
    try:
        settings = load_test_database_settings()
    except ValueError, OSError:
        pytest.fail(
            "Configure the isolated TEST_DB_* values in README.md.", pytrace=False
        )
    assert settings.port == 3306

    database = Database(settings)
    config = migration_config("target=test", "disposable=yes")
    try:
        with database.engine.connect() as connection:
            try:
                require_test_grants(connection)
            except SystemExit as error:
                raise pytest.fail.Exception(str(error), pytrace=False) from None
            present = set(inspect(connection).get_table_names())
            assert present <= TABLES_BY_REVISION["0010"] | {VERSION_TABLE}
            versions = (
                connection.exec_driver_sql("SELECT version_num FROM alembic_version")
                .scalars()
                .all()
                if VERSION_TABLE in present
                else []
            )
            if versions:
                assert len(versions) == 1 and versions[0] in TABLES_BY_REVISION
                assert present == TABLES_BY_REVISION[versions[0]] | {VERSION_TABLE}, (
                    "Test schema does not match its revision. Review it before migration cycling."
                )
            else:
                assert present <= {VERSION_TABLE}, "Test schema has unversioned tables."
            for table in reflect_revision(
                connection, present - {VERSION_TABLE}
            ).values():
                assert connection.scalar(
                    select(func.count()).select_from(table)
                ) == CATALOG_ROWS.get(table.name, 0), (
                    f"Disposable table {table.name} contains rows. Inspect fixture residue before running migration cycles."
                )

        if versions:
            assert_schema(database, versions[0])

        if present & TABLES_BY_REVISION["0006"]:
            command.downgrade(config, "0001")
        else:
            command.upgrade(config, "0001")
        assert_schema(database, "0001")

        command.upgrade(config, "0002")
        assert_schema(database, "0002")
        command.upgrade(config, "0003")
        assert_schema(database, "0003")
        check_verification_version_migration(database, config)
        assert_schema(database, "0004")
        with pytest.raises(SystemExit, match="disposable=yes"):
            command.downgrade(migration_config("target=test"), "0001")
        assert_schema(database, "0004")

        check_supply_demand_migration(database, config)
        check_otp_migration(database, config)
        check_geography_migration(database, config)

        command.downgrade(config, "0002")
        assert_schema(database, "0002")
        command.upgrade(config, "head")
        assert_schema(database, "0013")

        command.downgrade(config, "base")
        with database.engine.begin() as connection:
            tables = set(inspect(connection).get_table_names())
            assert tables <= {VERSION_TABLE}
            if VERSION_TABLE in tables:
                assert (
                    connection.scalar(text("SELECT COUNT(*) FROM alembic_version")) == 0
                )
                connection.exec_driver_sql("DROP TABLE alembic_version")
            assert not inspect(connection).get_table_names()

        command.upgrade(config, "head")
        assert_schema(database, "0013")
        command.upgrade(config, "head")
        assert_schema(database, "0013")
        command.check(config)
        yield database
    finally:
        database.engine.dispose()


def check_verification_version_migration(database: Database, config: Config) -> None:
    organisation_id = str(uuid4())
    admin_id = str(uuid4())
    decided_at = datetime(2026, 11, 30, 12, 0, 0, 123456)
    with database.engine.begin() as connection:
        tables = reflect_revision(connection, ("users", "organisations"))
        users, organisations = tables["users"], tables["organisations"]
        connection.execute(
            insert(users).values(
                id=admin_id,
                email_normalized=f"{admin_id}@example.invalid",
                role="ADMIN",
                display_name="Synthetic Verifier",
                password_hash="fixture-only",
            )
        )
        connection.execute(
            insert(organisations).values(
                id=organisation_id,
                name="Synthetic before upgrade",
                type="DONOR",
                verification_status="VERIFIED",
                verified_by=admin_id,
                verified_at=decided_at,
            )
        )

    def assert_preserved(*, versioned: bool) -> None:
        fields = "name, verification_status, verified_by, verified_at"
        if versioned:
            fields += ", verification_version"
        with database.engine.connect() as connection:
            stored = connection.exec_driver_sql(
                f"SELECT {fields} FROM organisations WHERE id = %s", (organisation_id,)
            ).one()
        expected = ("Synthetic before upgrade", "VERIFIED", admin_id, decided_at)
        assert stored == (expected + (0,) if versioned else expected)

    with cleanup_migration_fixture(
        database,
        organisations.delete().where(organisations.c.id == organisation_id),
        users.delete().where(users.c.id == admin_id),
    ):
        command.upgrade(config, "0004")
        assert_preserved(versioned=True)
        with pytest.raises(SystemExit, match="disposable=yes"):
            command.downgrade(migration_config("target=test"), "0003")
        assert_preserved(versioned=True)
        command.downgrade(config, "0003")
        assert_preserved(versioned=False)
        command.upgrade(config, "0004")
        assert_preserved(versioned=True)


def check_supply_demand_migration(database: Database, config: Config) -> None:
    """Compare all Phase 1 rows, including committed versions and audit references."""
    user_id, admin_id, org_id, location_id, audit_id = (str(uuid4()) for _ in range(5))
    decided_at = datetime(2026, 12, 3, 12, 0, 0, 123456)
    with database.engine.begin() as connection:
        tables = reflect_revision(connection, IDENTITY_TABLES)
        for actor_id, role in ((user_id, "DONOR"), (admin_id, "ADMIN")):
            connection.execute(
                insert(tables["users"]).values(
                    id=actor_id,
                    role=role,
                    email_normalized=f"{actor_id}@example.invalid",
                    display_name="Synthetic migration actor",
                    password_hash="fixture-only",
                )
            )
        connection.execute(
            insert(tables["organisations"]).values(
                id=org_id,
                name="Synthetic migration organisation",
                type="DONOR",
                verification_status="VERIFIED",
                verification_version=3,
                verified_by=admin_id,
                verified_at=decided_at,
            )
        )
        connection.execute(
            insert(tables["organisation_members"]).values(
                id=str(uuid4()),
                user_id=user_id,
                organisation_id=org_id,
                membership_role="OWNER",
            )
        )
        connection.execute(
            insert(tables["locations"]).values(
                id=location_id,
                organisation_id=org_id,
                label="Synthetic migration location",
                address_private="Synthetic fixture",
                latitude=Decimal("0.000001"),
                longitude=Decimal("-0.000001"),
            )
        )
        connection.execute(
            insert(tables["refresh_sessions"]).values(
                id=str(uuid4()),
                user_id=user_id,
                token_digest=bytes(range(32)),
                expires_at=EXPIRES,
            )
        )
        connection.execute(
            insert(tables["audit_logs"]).values(
                id=audit_id,
                actor_user_id=admin_id,
                entity_id=org_id,
                entity_type="organisation",
                action="ORGANISATION_VERIFICATION",
                created_at=decided_at,
                sanitized_metadata={
                    "from_status": "SUSPENDED",
                    "to_status": "VERIFIED",
                    "verification_version": 3,
                    "reason": "REVIEW_COMPLETED",
                },
            )
        )
        connection.execute(
            insert(tables["idempotency_keys"]).values(
                id=str(uuid4()),
                user_id=admin_id,
                operation="organisation.verify",
                key=bytes(32),
                request_digest=bytes(reversed(range(32))),
                safe_result_reference=audit_id,
                expires_at=EXPIRES,
            )
        )

    # The nested food fixture cleans up before these referenced identity rows.
    cleanup = (
        ("idempotency_keys", "safe_result_reference", [audit_id]),
        ("audit_logs", "id", [audit_id]),
        ("refresh_sessions", "user_id", [user_id]),
        ("organisation_members", "organisation_id", [org_id]),
        ("locations", "id", [location_id]),
        ("organisations", "id", [org_id]),
        ("users", "id", [user_id, admin_id]),
    )
    with cleanup_migration_fixture(
        database,
        *(
            tables[name].delete().where(tables[name].c[field].in_(ids))
            for name, field, ids in cleanup
        ),
    ):
        before = snapshot_rows(database, tables)
        command.upgrade(config, "0005")
        assert_schema(database, "0005")
        assert snapshot_rows(database, tables) == before
        command.upgrade(config, "0005")
        assert snapshot_rows(database, tables) == before
        with pytest.raises(SystemExit, match="disposable=yes"):
            command.downgrade(migration_config("target=test"), "0004")
        assert_schema(database, "0005")
        command.downgrade(config, "0004")
        assert_schema(database, "0004")
        assert snapshot_rows(database, tables) == before
        command.upgrade(config, "0005")
        assert_schema(database, "0005")
        assert snapshot_rows(database, tables) == before
        check_optional_preparation_migration(database, config, org_id, location_id)
        assert snapshot_rows(database, tables) == before


def check_optional_preparation_migration(
    database: Database, config: Config, org_id: str, location_id: str
) -> None:
    donation_id, unknown_id, declaration_id = (str(uuid4()) for _ in range(3))
    prepared = datetime(2035, 1, 1, 11, 30, 45, 123456)
    deadline = prepared + timedelta(hours=1)
    fixture = {
        "donor_org_id": org_id,
        "location_id": location_id,
        "food_name": "Synthetic migration donation",
        "category": "COOKED_VEG",
        "total_servings": 3,
        "collection_deadline": deadline,
    }
    with database.engine.begin() as connection:
        tables = reflect_revision(connection, ("donations", "food_safety_records"))
        donations, declarations = tables["donations"], tables["food_safety_records"]
        connection.execute(
            donations.insert().values(
                id=donation_id, preparation_at=prepared, **fixture
            )
        )
        connection.execute(
            declarations.insert().values(
                id=declaration_id,
                donation_id=donation_id,
                storage_requirement="CHILLED",
                handling_declaration="Synthetic migration declaration",
                allergen_codes=[],
                allergens_known=True,
                donor_attested_at=prepared,
            )
        )

    def snapshot():
        with database.engine.connect() as connection:
            return (
                connection.execute(
                    select(donations).where(donations.c.id == donation_id)
                ).one(),
                connection.execute(
                    select(declarations).where(
                        declarations.c.donation_id == donation_id
                    )
                ).one(),
            )

    with cleanup_migration_fixture(
        database,
        declarations.delete().where(declarations.c.id == declaration_id),
        donations.delete().where(donations.c.id.in_([donation_id, unknown_id])),
    ):
        before = snapshot()
        command.upgrade(config, "0006")
        assert_schema(database, "0006")
        assert snapshot() == before
        with database.engine.begin() as connection:
            connection.execute(
                donations.insert().values(id=unknown_id, preparation_at=None, **fixture)
            )
            assert (
                connection.execute(
                    select(donations.c.preparation_at).where(
                        donations.c.id == unknown_id
                    )
                ).scalar_one()
                is None
            )
            # PyMySQL maps CHECK error 3819 to OperationalError.
            with pytest.raises((IntegrityError, OperationalError)) as error:
                connection.execute(
                    donations.insert().values(
                        id=str(uuid4()), preparation_at=deadline, **fixture
                    )
                )
            assert error.value.orig.args[0] == 3819
            assert "ck_donations_time_window" in error.value.orig.args[1]
        with pytest.raises(SystemExit, match="disposable=yes"):
            command.downgrade(migration_config("target=test"), "0005")
        with pytest.raises(SystemExit, match="unknown preparation"):
            command.downgrade(config, "0005")
        assert_schema(database, "0006")
        with database.engine.begin() as connection:
            connection.execute(donations.delete().where(donations.c.id == unknown_id))
        command.downgrade(config, "0005")
        assert_schema(database, "0005")
        assert snapshot() == before
        command.upgrade(config, "0006")
        assert_schema(database, "0006")
        assert snapshot() == before
        command.upgrade(config, "0007")
        assert_schema(database, "0007")
        assert snapshot() == before
        with database.engine.begin() as connection:
            tables_at_0007 = reflect_revision(connection, TABLES_BY_REVISION["0007"])
            listings = tables_at_0007["donations"]
            assert (
                connection.scalar(
                    select(listings.c.listing_kind).where(listings.c.id == donation_id)
                )
                == "DECLARED"
            )
            connection.execute(
                listings.insert().values(
                    id=unknown_id, listing_kind="SYNTHETIC", **fixture
                )
            )
            with pytest.raises((IntegrityError, OperationalError)) as error:
                connection.execute(
                    listings.insert().values(
                        id=str(uuid4()),
                        listing_kind="SYNTHETIC",
                        preparation_at=prepared,
                        **fixture,
                    )
                )
            assert error.value.orig.args[0] == 3819
            assert "ck_donations_listing_kind" in error.value.orig.args[1]
        with pytest.raises(SystemExit, match="synthetic listings"):
            command.downgrade(config, "0006")
        preserved = snapshot_rows(database, tables_at_0007)
        command.upgrade(config, "0008")
        assert_schema(database, "0008")
        assert snapshot_rows(database, tables_at_0007) == preserved
        with database.engine.connect() as connection:
            assert (
                connection.exec_driver_sql(
                    "SELECT COUNT(*) FROM reservations"
                ).scalar_one()
                == 0
            )
            assert (
                connection.exec_driver_sql(
                    "SELECT COUNT(*) FROM donations WHERE pickup_snapshot IS NOT NULL"
                ).scalar_one()
                == 0
            )
        with pytest.raises(SystemExit, match="disposable=yes"):
            command.downgrade(migration_config("target=test"), "0007")
        command.downgrade(config, "0007")
        assert snapshot_rows(database, tables_at_0007) == preserved
        with database.engine.begin() as connection:
            connection.execute(donations.delete().where(donations.c.id == unknown_id))
        command.downgrade(config, "0006")
        assert_schema(database, "0006")
        assert snapshot() == before
        command.upgrade(config, "0007")
        assert_schema(database, "0007")
        assert snapshot() == before


def check_otp_migration(database: Database, config: Config) -> None:
    command.upgrade(config, "0008")
    actor, donor, recipient, location, donation_id = [str(uuid4()) for _ in range(5)]
    reservation_ids = [str(uuid4()) for _ in range(3)]
    created = datetime(2034, 12, 31)
    with database.engine.begin() as connection:
        tables = reflect_revision(connection, TABLES_BY_REVISION["0008"])
    users, orgs, locations, donations, reservations, audits, keys = (
        tables[name]
        for name in (
            "users",
            "organisations",
            "locations",
            "donations",
            "reservations",
            "audit_logs",
            "idempotency_keys",
        )
    )
    with cleanup_migration_fixture(
        database,
        keys.delete().where(keys.c.user_id == actor),
        audits.delete().where(audits.c.actor_user_id == actor),
        reservations.delete().where(reservations.c.id.in_(reservation_ids)),
        donations.delete().where(donations.c.id == donation_id),
        locations.delete().where(locations.c.id == location),
        orgs.delete().where(orgs.c.id.in_([donor, recipient])),
        users.delete().where(users.c.id == actor),
    ):
        event = str(uuid4())
        with database.engine.begin() as connection:
            connection.execute(
                users.insert().values(
                    id=actor,
                    display_name="Fixture owner",
                    role="RECIPIENT",
                    email_normalized=f"{actor}@example.invalid",
                    password_hash="fixture",
                )
            )
            connection.execute(
                orgs.insert(),
                [
                    {"id": donor, "name": "Synthetic donor", "type": "DONOR"},
                    {
                        "id": recipient,
                        "name": "Synthetic recipient",
                        "type": "RECIPIENT",
                    },
                ],
            )
            connection.execute(
                locations.insert().values(
                    id=location,
                    organisation_id=donor,
                    label="Fixture",
                    address_private="Synthetic location",
                    latitude=0,
                    longitude=0,
                )
            )
            connection.execute(
                donations.insert().values(
                    id=donation_id,
                    donor_org_id=donor,
                    location_id=location,
                    food_name="Synthetic meal",
                    category="COOKED_VEG",
                    total_servings=10,
                    reserved_servings=3,
                    collection_deadline=EXPIRES,
                    listing_kind="SYNTHETIC",
                    pickup_snapshot={
                        "label": "Fixture",
                        "address": "Synthetic location",
                    },
                )
            )
            connection.execute(
                reservations.insert(),
                [
                    {
                        "id": id_,
                        "donation_id": donation_id,
                        "recipient_org_id": recipient,
                        "servings": 3,
                        "status": status,
                        "created_at": created,
                        "expires_at": EXPIRES,
                        "ended_at": ended,
                    }
                    for id_, (status, ended) in zip(
                        reservation_ids,
                        [
                            ("ACTIVE", None),
                            ("CANCELLED", created + timedelta(hours=1)),
                            ("EXPIRED", EXPIRES),
                        ],
                        strict=True,
                    )
                ],
            )
            connection.execute(
                audits.insert().values(
                    id=event,
                    actor_user_id=actor,
                    entity_type="reservation",
                    entity_id=reservation_ids[0],
                    action="RESERVATION_CREATED",
                    sanitized_metadata={
                        "donation_id": donation_id,
                        "organisation_id": recipient,
                    },
                )
            )
            connection.execute(
                keys.insert().values(
                    id=str(uuid4()),
                    user_id=actor,
                    operation="reservation.create",
                    key=bytes(32),
                    request_digest=bytes(32),
                    safe_result_reference=event,
                    expires_at=EXPIRES,
                )
            )
        preserved = snapshot_rows(database, tables)
        command.upgrade(config, "0009")
        assert_schema(database, "0009")
        assert snapshot_rows(database, tables) == preserved
        with database.engine.connect() as connection:
            assert all(
                connection.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar_one()
                == 0
                for name in OTP_TABLES
            )
        with database.engine.connect() as connection:
            context = MigrationContext.configure(
                connection, opts={"include_object": include_revision_0009_object}
            )
            assert compare_metadata(context, Base.metadata) == []
        with pytest.raises(SystemExit, match="disposable=yes"):
            command.downgrade(migration_config("target=test"), "0008")
        command.downgrade(config, "0008")
        assert_schema(database, "0008")
        assert snapshot_rows(database, tables) == preserved


def include_revision_0009_object(obj, name, kind, reflected, compare_to) -> bool:
    # Compare the OTP-era schema without asking Alembic to treat it as the current head.
    if kind == "column" and (
        (
            obj.table.name == "donations"
            and name
            in {"food_items", "food_name", "category", "total_servings", "photo_jpeg"}
        )
        or (obj.table.name == "reservations" and name in {"servings", "whole_slot"})
        or (obj.table.name == "organisations" and name == "pickup_contact")
    ):
        return False
    if name in {"ck_donations_content_mode", "uq_reservations_whole_slot"}:
        return False
    if reflected:
        return True
    if kind == "table":
        return name not in GEO_TABLES
    if obj.table.name == "locations":
        return name not in {
            "geo_fixture_site_id",
            "publish_coarse_area",
            "uq_locations_org_id",
            "ix_locations_geo_site",
            "fk_locations_geo_site",
            "ck_locations_publish_coarse",
            "ck_locations_publish_mapped",
        }
    return True


def check_geography_migration(database: Database, config: Config) -> None:
    command.upgrade(config, "0009")
    with database.engine.begin() as connection:
        original = reflect_revision(connection, TABLES_BY_REVISION["0009"])
        org = str(uuid4())
        recipient = str(uuid4())
        place = str(uuid4())
        donation = str(uuid4())
        pickup = str(uuid4())
        connection.execute(
            original["organisations"]
            .insert()
            .values(
                id=org,
                name="Synthetic legacy donor",
                type="DONOR",
                verification_status="VERIFIED",
                verification_version=3,
            )
        )
        connection.execute(
            original["locations"]
            .insert()
            .values(
                id=place,
                organisation_id=org,
                label="Legacy fictional place",
                address_private="Legacy fictional address",
                latitude=0,
                longitude=0,
            )
        )
        connection.execute(
            original["organisations"]
            .insert()
            .values(
                id=recipient,
                name="Synthetic legacy recipient",
                type="RECIPIENT",
                verification_status="VERIFIED",
            )
        )
        connection.execute(
            original["donations"]
            .insert()
            .values(
                id=donation,
                donor_org_id=org,
                location_id=place,
                food_name="Fictional soup",
                category="COOKED_VEG",
                listing_kind="SYNTHETIC",
                total_servings=10,
                reserved_servings=4,
                pickup_snapshot={
                    "label": "Legacy fictional place",
                    "address": "Legacy fictional address",
                },
                collection_deadline=EXPIRES,
            )
        )
        connection.execute(
            original["reservations"]
            .insert()
            .values(
                id=pickup,
                donation_id=donation,
                recipient_org_id=recipient,
                servings=4,
                status="ACTIVE",
                created_at=datetime(2034, 12, 31),
                expires_at=EXPIRES,
            )
        )
    with cleanup_migration_fixture(
        database,
        original["reservations"]
        .delete()
        .where(original["reservations"].c.id == pickup),
        original["donations"].delete().where(original["donations"].c.id == donation),
        original["locations"].delete().where(original["locations"].c.id == place),
        original["organisations"]
        .delete()
        .where(original["organisations"].c.id.in_([org, recipient])),
    ):
        before = snapshot_rows(database, original)
        command.upgrade(config, "0010")
        assert_schema(database, "0010")
        assert snapshot_rows(database, original) == before
        with database.engine.connect() as connection:
            location = Base.metadata.tables["locations"]
            assert connection.execute(
                select(
                    location.c.geo_fixture_site_id, location.c.publish_coarse_area
                ).where(location.c.id == place)
            ).one() == (None, 0)
            for name in GEO_TABLES:
                table = Base.metadata.tables[name]
                assert connection.scalar(
                    select(func.count()).select_from(table)
                ) == CATALOG_ROWS.get(name, 0)
        command.upgrade(config, "0011")
        assert_schema(database, "0011")
        assert snapshot_rows(database, original) == before
        with database.engine.connect() as connection:
            assert (
                connection.exec_driver_sql(
                    "SELECT food_items FROM donations WHERE id = %s", (donation,)
                ).scalar_one()
                is None
            )
            assert (
                connection.exec_driver_sql(
                    "SELECT whole_slot FROM reservations WHERE id = %s", (pickup,)
                ).scalar_one()
                is None
            )
        command.upgrade(config, "0012")
        assert_schema(database, "0012")
        assert snapshot_rows(database, original) == before
        with database.engine.connect() as connection:
            assert (
                connection.exec_driver_sql(
                    "SELECT photo_jpeg FROM donations WHERE id = %s", (donation,)
                ).scalar_one()
                is None
            )
        command.upgrade(config, "0013")
        assert_schema(database, "0013")
        assert snapshot_rows(database, original) == before
        with database.engine.connect() as connection:
            assert (
                connection.exec_driver_sql(
                    "SELECT pickup_contact FROM organisations WHERE id = %s", (org,)
                ).scalar_one()
                is None
            )
        command.check(config)
        command.downgrade(config, "0009")
        assert snapshot_rows(database, original) == before


def assert_schema(database: Database, revision: str) -> None:
    tables = TABLES_BY_REVISION[revision]
    with database.engine.connect() as connection:
        inspector = inspect(connection)
        assert set(inspector.get_table_names()) == tables | {VERSION_TABLE}
        assert (
            connection.scalar(text("SELECT version_num FROM alembic_version"))
            == revision
        )
        schema_collation = connection.scalar(
            text(
                "SELECT DEFAULT_COLLATION_NAME FROM information_schema.SCHEMATA "
                "WHERE SCHEMA_NAME = DATABASE()"
            )
        )
        table_info = connection.exec_driver_sql(
            "SELECT TABLE_NAME, ENGINE, TABLE_COLLATION FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME <> 'alembic_version'"
        ).all()
        assert len(table_info) == len(tables)
        assert all(
            engine == "InnoDB" and collation == schema_collation
            for _, engine, collation in table_info
        )

        for name in tables:
            table = Base.metadata.tables[name]
            reflected = {
                column["name"]: column for column in inspector.get_columns(name)
            }
            columns = set(table.columns.keys())
            if name == "organisations" and revision < "0004":
                columns.remove("verification_version")
            if name == "donations" and revision < "0007":
                columns.remove("listing_kind")
            if name == "donations" and revision < "0008":
                columns.remove("pickup_snapshot")
            if name == "locations" and revision < "0010":
                columns -= {"geo_fixture_site_id", "publish_coarse_area"}
            if revision < "0011":
                columns -= {"food_items", "whole_slot"}
            if revision < "0012":
                columns.discard("photo_jpeg")
            if revision < "0013":
                columns.discard("pickup_contact")
            assert set(reflected) == columns
            for column_name in columns:
                column = table.columns[column_name]
                actual = reflected[column.name]
                nullable = column.nullable
                if revision < "0011" and (
                    (
                        name == "donations"
                        and column_name in {"food_name", "category", "total_servings"}
                    )
                    or (name == "reservations" and column_name == "servings")
                ):
                    nullable = False
                if (
                    name == "donations"
                    and column.name == "preparation_at"
                    and revision < "0006"
                ):
                    nullable = False
                assert actual["nullable"] == nullable
                if column.name == "verification_version":
                    assert actual["type"].unsigned
                    assert actual["default"] in {"0", "'0'"}
                if getattr(column.type, "collation", None):
                    assert actual["type"].collation == column.type.collation
                if column.name in {"created_at", "updated_at"}:
                    assert actual["type"].fsp == 6
                    assert actual["default"].lower() in {
                        "utc_timestamp(6)",
                        "(utc_timestamp(6))",
                    }
            # MySQL exposes every primary key under its reserved name PRIMARY.
            assert inspector.get_pk_constraint(name)["constrained_columns"] == list(
                table.primary_key.columns.keys()
            )
            assert {
                check["name"] for check in inspector.get_check_constraints(name)
            } == {
                constraint.name
                for constraint in table.constraints
                if isinstance(constraint, CheckConstraint)
                and (
                    revision >= "0007" or constraint.name != "ck_donations_listing_kind"
                )
                and (
                    revision >= "0008"
                    or constraint.name != "ck_donations_pickup_snapshot"
                )
                and (
                    revision >= "0009" or constraint.name != "ck_reservations_lifecycle"
                )
                and (
                    revision >= "0010"
                    or not constraint.name.startswith("ck_locations_publish")
                )
                and (
                    revision >= "0011" or constraint.name != "ck_donations_content_mode"
                )
            } | (
                {"ck_reservations_status"}
                if name == "reservations" and revision == "0008"
                else set()
            )
            assert {
                fk["name"]: fk.get("options", {}).get("ondelete", "RESTRICT")
                for fk in inspector.get_foreign_keys(name)
            } == {
                fk.name: fk.ondelete
                for fk in table.foreign_key_constraints
                if revision >= "0010" or fk.name != "fk_locations_geo_site"
            }
            if name in SUPPLY_DEMAND_TABLES | {"reservations"}:
                for column in table.columns:
                    if column.name not in columns:
                        continue
                    actual = reflected[column.name]
                    assert isinstance(actual["type"], type(column.type))
                    for attribute in (
                        "length",
                        "fsp",
                        "precision",
                        "scale",
                        "display_width",
                    ):
                        expected = getattr(column.type, attribute, None)
                        if expected is not None:
                            assert getattr(actual["type"], attribute) == expected
                    assert bool(getattr(actual["type"], "unsigned", False)) == bool(
                        getattr(column.type, "unsigned", False)
                    )
                    if column.name in {"reserved_servings", "completed_servings"}:
                        assert actual["default"].strip("'") == "0"
                    elif column.name == "lifecycle":
                        assert actual["default"].strip("'") == "OPEN"
                    elif column.name == "listing_kind":
                        assert actual["default"].strip("'") == "DECLARED"
                    elif column.name == "whole_slot":
                        generated = actual["computed"]
                        assert generated["persisted"] is False
                        normalized = sub(
                            r"[\s()`]|_utf8mb[34]", "", generated["sqltext"]
                        ).upper()
                        assert (
                            normalized
                            == "CASEWHENSERVINGSISNULLANDSTATUSIN'ACTIVE','COMPLETED'THEN1ELSENULLEND"
                        )
                    elif column.name in {"open_slot", "active_slot"}:
                        generated = actual["computed"]
                        assert generated["persisted"] is False
                        normalized = sub(
                            r"[\s()`]|_utf8mb[34]", "", generated["sqltext"]
                        )
                        predicate = (
                            "LIFECYCLE='OPEN'"
                            if column.name == "open_slot"
                            else "STATUS='ACTIVE'"
                        )
                        assert (
                            normalized.upper() == f"CASEWHEN{predicate}THEN1ELSENULLEND"
                        )
                    elif column.name not in {"created_at", "updated_at"}:
                        assert actual["default"] is None
                expected_indexes = {
                    index.name: (list(index.columns.keys()), bool(index.unique))
                    for index in table.indexes
                } | {
                    key.name: (list(key.columns.keys()), True)
                    for key in table.constraints
                    if isinstance(key, UniqueConstraint)
                }
                if revision < "0011" and name == "reservations":
                    expected_indexes.pop("uq_reservations_whole_slot")
                assert {
                    index["name"]: (index["column_names"], bool(index["unique"]))
                    for index in inspector.get_indexes(name)
                } == expected_indexes
                assert set(
                    connection.exec_driver_sql(
                        "SELECT DISTINCT ENFORCED FROM information_schema.TABLE_CONSTRAINTS "
                        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s "
                        "AND CONSTRAINT_TYPE = 'CHECK'",
                        (name,),
                    ).scalars()
                ) == {"YES"}


def test_alembic_upgrade_on_isolated_mysql(migrated_database) -> None:
    assert_schema(migrated_database, "0013")


@pytest.fixture
def identity_graph(migrated_database):
    with migrated_database.sessions() as session:
        donor = User(
            email_normalized="donor.with+tag@example.invalid",
            display_name="Synthetic donor",
            password_hash="synthetic-hash-placeholder",
            role="DONOR",
        )
        admin = User(
            email_normalized="admin@example.invalid",
            display_name="Synthetic administrator",
            password_hash="synthetic-hash-placeholder",
            role="ADMIN",
        )
        org = Organisation(name="Synthetic organisation", type="DONOR", verifier=admin)
        member = OrganisationMember(
            user=donor, organisation=org, membership_role="OWNER"
        )
        location = Location(
            organisation=org,
            label="Synthetic location",
            address_private="Synthetic fixture",
            latitude=Decimal("90"),
            longitude=Decimal("-180"),
        )
        predecessor = RefreshSession(
            user=donor, token_digest=bytes(32), expires_at=EXPIRES
        )
        successor = RefreshSession(
            user=donor,
            token_digest=bytes([1]) * 32,
            expires_at=EXPIRES,
            predecessor=predecessor,
        )
        event = AuditLog(
            actor=admin,
            action="TEST_EVENT",
            entity_type="organisation",
            entity_id=str(uuid4()),
            sanitized_metadata={"result": "synthetic"},
        )
        session.add_all([member, location, successor, event])
        session.flush()
        yield (
            session,
            donor,
            admin,
            org,
            member,
            location,
            predecessor,
            successor,
            event,
        )


def test_identity_graph_round_trips_defaults_and_exact_email(identity_graph) -> None:
    session, donor, admin, org, member, location, predecessor, successor, event = (
        identity_graph
    )
    session.add_all(
        [
            User(
                email_normalized="dónor.with+tag@example.invalid",
                display_name="Synthetic accent fixture",
                password_hash="synthetic-hash-placeholder",
                role="RECIPIENT",
            ),
            RefreshSession(
                user=donor, token_digest=bytes([2]) * 32, expires_at=EXPIRES
            ),
            AuditLog(
                action="SYSTEM_EVENT",
                entity_type="organisation",
                entity_id=org.id,
                sanitized_metadata={},
            ),
        ]
    )
    session.flush()
    session.expire_all()
    assert donor.is_active == 1
    assert abs(donor.created_at - datetime.now(UTC).replace(tzinfo=None)) < timedelta(
        minutes=1
    )
    assert donor.created_at == donor.updated_at
    assert donor.email_normalized == "donor.with+tag@example.invalid"
    assert org.verification_status == "PENDING"
    assert org.verification_version == 0
    assert org.verifier is admin
    assert org.memberships == [member]
    assert org.locations == [location]
    assert location.latitude == Decimal("90")
    assert location.longitude == Decimal("-180")
    assert successor.predecessor is predecessor
    assert predecessor.rotated_from is None
    assert event.actor is admin
    assert event.sanitized_metadata == {"result": "synthetic"}


# MySQL errors 1062, 1452 and 3819 identify unique, foreign-key and CHECK violations.
@pytest.mark.parametrize(
    ("model", "overrides", "code"),
    [
        (User, {"email_normalized": "donor.with+tag@example.invalid"}, 1062),
        (User, {"role": "donor"}, 3819),
        (User, {"role": "UNKNOWN"}, 3819),
        (User, {"is_active": 2}, 3819),
        (Organisation, {"type": "donor"}, 3819),
        (Organisation, {"type": "ADMIN"}, 3819),
        (Organisation, {"verification_status": "verified"}, 3819),
        (Organisation, {"verification_status": "UNKNOWN"}, 3819),
        (Organisation, {"verified_by": "missing"}, 1452),
        (OrganisationMember, {}, 1062),
        (OrganisationMember, {"membership_role": "owner"}, 3819),
        (OrganisationMember, {"membership_role": "ADMIN"}, 3819),
        (OrganisationMember, {"user_id": "missing"}, 1452),
        (OrganisationMember, {"organisation_id": "missing"}, 1452),
        (Location, {"organisation_id": "missing"}, 1452),
        (Location, {"latitude": Decimal("90.000001")}, 3819),
        (Location, {"latitude": Decimal("-90.000001")}, 3819),
        (Location, {"longitude": Decimal("180.000001")}, 3819),
        (Location, {"longitude": Decimal("-180.000001")}, 3819),
        (RefreshSession, {"user_id": "missing"}, 1452),
        (RefreshSession, {"rotated_from": "missing"}, 1452),
        (RefreshSession, {"token_digest": bytes(32)}, 1062),
        (RefreshSession, {"rotated_from": "predecessor"}, 1062),
        (AuditLog, {"actor_user_id": "missing"}, 1452),
    ],
)
def test_invalid_identity_records_are_rejected(
    identity_graph, model, overrides, code
) -> None:
    session, donor, _, org, member, _, predecessor, _, _ = identity_graph
    records = {
        User: dict(
            email_normalized="new@example.invalid",
            display_name="Synthetic user",
            password_hash="synthetic-hash-placeholder",
            role="DONOR",
        ),
        Organisation: dict(name="Synthetic organisation", type="DONOR"),
        OrganisationMember: dict(
            user_id=member.user_id, organisation_id=org.id, membership_role="OWNER"
        ),
        Location: dict(
            organisation_id=org.id,
            label="Synthetic location",
            address_private="Synthetic fixture",
            latitude=Decimal("0"),
            longitude=Decimal("0"),
        ),
        RefreshSession: dict(
            user_id=donor.id, token_digest=bytes([3]) * 32, expires_at=EXPIRES
        ),
        AuditLog: dict(
            action="TEST_EVENT",
            entity_type="organisation",
            entity_id=org.id,
            sanitized_metadata={},
        ),
    }
    values = records[model] | overrides
    if values.get("rotated_from") == "predecessor":
        values["rotated_from"] = predecessor.id
    # PyMySQL reports MySQL CHECK error 3819 as OperationalError.
    with pytest.raises((IntegrityError, OperationalError)) as error:
        session.execute(insert(model).values(**values))
    assert error.value.orig.args[0] == code


@pytest.mark.parametrize(
    "record_index", [1, 2, 3, 6], ids=["donor", "admin", "org", "session"]
)
def test_referenced_identity_records_cannot_be_deleted(
    identity_graph, record_index
) -> None:
    session = identity_graph[0]
    record = identity_graph[record_index]
    model = type(record)
    with pytest.raises(IntegrityError) as error:
        session.execute(delete(model).where(model.id == record.id))
    assert error.value.orig.args[0] == 1451

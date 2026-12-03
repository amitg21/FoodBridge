from argparse import Namespace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import CheckConstraint, delete, func, insert, inspect, select, text
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from alembic import command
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
IDENTITY_TABLES = set(Base.metadata.tables)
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
            assert connection.exec_driver_sql(
                "SELECT DATABASE(), CURRENT_USER()"
            ).one() == ("foodbridge_test", "foodbridge_test@127.0.0.1")
            present = set(inspect(connection).get_table_names())
            assert present <= IDENTITY_TABLES | {VERSION_TABLE}
            for table in Base.metadata.tables.values():
                if table.name in present:
                    assert (
                        connection.scalar(select(func.count()).select_from(table)) == 0
                    ), (
                        "Existing test fixtures must be removed before running migration cycles."
                    )

        if present & IDENTITY_TABLES:
            command.downgrade(config, "0001")
        else:
            command.upgrade(config, "0001")
        with database.engine.connect() as connection:
            assert set(inspect(connection).get_table_names()) == {VERSION_TABLE}
            assert (
                connection.scalar(text("SELECT version_num FROM alembic_version"))
                == "0001"
            )

        command.upgrade(config, "0002")
        with database.engine.connect() as connection:
            assert set(inspect(connection).get_table_names()) == (
                IDENTITY_TABLES - {"idempotency_keys"}
            ) | {VERSION_TABLE}
        command.upgrade(config, "0003")
        check_verification_version_migration(database, config)
        assert_identity_schema(database)
        with pytest.raises(SystemExit, match="disposable=yes"):
            command.downgrade(migration_config("target=test"), "0001")
        assert_identity_schema(database)

        command.downgrade(config, "0002")
        with database.engine.connect() as connection:
            assert "idempotency_keys" not in inspect(connection).get_table_names()
            assert (
                connection.scalar(text("SELECT version_num FROM alembic_version"))
                == "0002"
            )
        command.upgrade(config, "head")
        assert_identity_schema(database)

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
        assert_identity_schema(database)
        command.upgrade(config, "head")
        assert_identity_schema(database)
        command.check(config)
        yield database
    finally:
        database.engine.dispose()


def check_verification_version_migration(database: Database, config: Config) -> None:
    organisation_id = str(uuid4())
    admin_id = str(uuid4())
    decided_at = datetime(2026, 11, 30, 12, 0, 0, 123456)
    with database.engine.begin() as connection:
        connection.execute(
            insert(User).values(
                id=admin_id,
                email_normalized=f"{admin_id}@example.invalid",
                role="ADMIN",
                display_name="Synthetic Verifier",
                password_hash="fixture-only",
            )
        )
        connection.execute(
            insert(Organisation).values(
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

    command.upgrade(config, "0004")
    assert_preserved(versioned=True)
    with pytest.raises(SystemExit, match="disposable=yes"):
        command.downgrade(migration_config("target=test"), "0003")
    assert_preserved(versioned=True)
    command.downgrade(config, "0003")
    assert_preserved(versioned=False)
    command.upgrade(config, "0004")
    assert_preserved(versioned=True)

    with database.engine.begin() as connection:
        connection.execute(
            delete(Organisation).where(Organisation.id == organisation_id)
        )
        connection.execute(delete(User).where(User.id == admin_id))


def assert_identity_schema(database: Database) -> None:
    with database.engine.connect() as connection:
        inspector = inspect(connection)
        assert set(inspector.get_table_names()) == IDENTITY_TABLES | {VERSION_TABLE}
        assert (
            connection.scalar(text("SELECT version_num FROM alembic_version")) == "0004"
        )
        version = next(
            column
            for column in inspector.get_columns("organisations")
            if column["name"] == "verification_version"
        )
        assert version["type"].unsigned
        assert version["default"] in {"0", "'0'"}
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
        assert len(table_info) == len(IDENTITY_TABLES)
        assert all(
            engine == "InnoDB" and collation == schema_collation
            for _, engine, collation in table_info
        )

        for table in Base.metadata.tables.values():
            name = table.name
            reflected = {
                column["name"]: column for column in inspector.get_columns(name)
            }
            assert set(reflected) == set(table.columns.keys())
            for column in table.columns:
                actual = reflected[column.name]
                assert actual["nullable"] == column.nullable
                if getattr(column.type, "collation", None):
                    assert actual["type"].collation == column.type.collation
                if column.name in {"created_at", "updated_at"}:
                    assert actual["type"].fsp == 6
                    assert actual["default"].lower() in {
                        "utc_timestamp(6)",
                        "(utc_timestamp(6))",
                    }
            # MySQL exposes every primary key under its reserved name PRIMARY.
            assert inspector.get_pk_constraint(name)["constrained_columns"] == ["id"]
            assert {
                check["name"] for check in inspector.get_check_constraints(name)
            } == {
                constraint.name
                for constraint in table.constraints
                if isinstance(constraint, CheckConstraint)
            }
            assert {
                fk["name"]: fk.get("options", {}).get("ondelete", "RESTRICT")
                for fk in inspector.get_foreign_keys(name)
            } == {fk.name: fk.ondelete for fk in table.foreign_key_constraints}


def test_alembic_upgrade_on_isolated_mysql(migrated_database) -> None:
    assert_identity_schema(migrated_database)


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

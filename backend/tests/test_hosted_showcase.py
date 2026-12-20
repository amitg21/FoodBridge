from argparse import Namespace
from pathlib import Path
from secrets import token_urlsafe
from unittest.mock import Mock

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.pool import NullPool

from alembic import command
from app.cli import create_admin, migrate_showcase
from app.core.auth_security import AuthError
from app.core.config import DatabaseSettings, load_showcase_database_settings
from app.core.database import Database
from app.main import app
from app.services.auth import AuthService
from app.services.maintenance import RequestMaintenance

DOMAIN = "foodbridge-fixture.up.railway.app"
PROXY = {"x-forwarded-proto": "https"}


@pytest.fixture
def hosted(monkeypatch):
    for key, value in {
        "FOODBRIDGE_HOSTED_MODE": "true",
        "FOODBRIDGE_PUBLIC_HOST": DOMAIN,
        "FOODBRIDGE_DEMO_MODE": "true",
        "DB_HOST": "mysql.railway.internal",
        "DB_NAME": "foodbridge_showcase",
        "DB_USER": "foodbridge_app",
        "DB_PASSWORD": "synthetic-database-fixture",
        "JWT_SECRET": token_urlsafe(32),
        "OTP_SECRET": token_urlsafe(32),
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(Database, "is_ready", lambda self: True)
    monkeypatch.setattr(Database, "schema_is_current", lambda self: True)
    with TestClient(app, base_url=f"http://{DOMAIN}") as client:
        yield client


def test_hosted_ingress_and_readiness(hosted):
    assert isinstance(app.state.database.engine.pool, NullPool)
    assert app.state.demo_mode is False
    assert hosted.get("/api/v1/health", headers=PROXY).json() == {"status": "ok"}
    assert hosted.get("/api/v1/ready", headers=PROXY).status_code == 200
    probe = {"host": "healthcheck.railway.app"}
    assert hosted.get("/api/v1/ready", headers=probe).status_code == 200
    assert hosted.get("/api/v1/users/me", headers=probe | PROXY).status_code == 404
    assert hosted.get("/api/v1/users/me").status_code == 403
    assert hosted.get("/api/v1/users/me", headers=PROXY).status_code == 401
    assert hosted.get("/docs", headers=PROXY).status_code == 404
    assert hosted.get("/openapi.json", headers=PROXY).status_code == 404
    assert (
        hosted.get(
            "/api/v1/health", headers=PROXY | {"host": "foreign.invalid"}
        ).status_code
        == 404
    )


def test_hosted_registration_roles_and_shared_limit(hosted, monkeypatch):
    monkeypatch.setattr("app.core.auth_security.monotonic", lambda: 0)
    persist = Mock(
        side_effect=lambda db, hashed, body, role, event: {
            "id": "synthetic-user",
            "email": body.email,
            "display_name": body.display_name,
            "role": role,
        }
    )
    monkeypatch.setattr("app.services.auth.create_account", persist)
    payload = {
        "email": "reviewer@example.invalid",
        "password": "a-synthetic-password",
        "display_name": "Portfolio reviewer",
        "role": "DONOR",
    }
    path = "/api/v1/auth/register"
    assert (
        hosted.post(path, json=payload | {"role": "ADMIN"}, headers=PROXY).status_code
        == 422
    )
    for index in range(8):
        role = "DONOR" if index % 2 else "RECIPIENT"
        response = hosted.post(path, json=payload | {"role": role}, headers=PROXY)
        assert response.status_code == 201
        assert response.json()["role"] == role
    response = hosted.post(
        path, json=payload, headers=PROXY | {"x-forwarded-for": "203.0.113.10"}
    )
    assert response.status_code == 429
    assert response.headers["Retry-After"]
    assert persist.call_count == 8


def test_active_routes_enable_workflow_and_keep_fixture_routes_local(
    hosted, monkeypatch
):
    monkeypatch.setattr(
        AuthService, "current_user", lambda self, token: Mock(role="DONOR", id="actor")
    )
    monkeypatch.setattr(RequestMaintenance, "run_if_due", lambda self: None)
    search = Mock(return_value=[])
    monkeypatch.setattr("app.api.v1.geography.search_places", search)
    headers = PROXY | {"authorization": "Bearer fixture"}
    response = hosted.get(
        "/api/v1/geography/place-search?query=Fictional", headers=headers
    )
    assert response.status_code == 200 and response.json() == []
    search.assert_called_once_with("Fictional")
    assert hosted.get("/api/v1/geography/catalog", headers=headers).status_code == 404
    assert hosted.get("/api/v1/locations", headers=headers).status_code == 404


@pytest.mark.parametrize(
    ("module", "constructor", "path"),
    [
        ("donations", "DonationService", "/api/v1/donations"),
        ("reservations", "ReservationService", "/api/v1/reservations"),
        ("home", "HomeService", "/api/v1/users/me/home"),
    ],
)
def test_hosted_services_receive_showcase_mode(
    hosted, monkeypatch, module, constructor, path
):
    monkeypatch.setattr(
        AuthService, "current_user", lambda self, token: Mock(id="actor")
    )
    monkeypatch.setattr(RequestMaintenance, "run_if_due", lambda self: None)
    service = Mock(side_effect=AuthError(503, "DEPENDENCY_UNAVAILABLE", "Fixture"))
    monkeypatch.setattr(f"app.api.v1.{module}.{constructor}", service)
    response = hosted.get(path, headers=PROXY | {"authorization": "Bearer fixture"})
    assert response.status_code == 503
    assert service.call_args.kwargs["demo_mode"] is True


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ("schema", "The database schema needs to be updated."),
        ("otp", "Pickup confirmation is unavailable."),
        ("db", "Database is unavailable."),
    ],
)
def test_hosted_unavailable_states(hosted, monkeypatch, change, expected):
    if change == "otp":
        monkeypatch.setattr(app.state, "otp_key", None)
    else:
        method = "schema_is_current" if change == "schema" else "is_ready"
        monkeypatch.setattr(Database, method, lambda self: False)
    assert hosted.get("/api/v1/health", headers=PROXY).status_code == 200
    response = hosted.get("/api/v1/ready", headers=PROXY)
    assert response.status_code == 503
    assert response.json()["error"]["message"] == expected


def test_railway_environment_without_explicit_mode_fails_closed(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_ID", "fixture")
    monkeypatch.delenv("FOODBRIDGE_HOSTED_MODE", raising=False)
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert (
            client.get(
                "/api/v1/ready", headers={"host": "healthcheck.railway.app"}
            ).status_code
            == 503
        )
        assert client.post("/api/v1/auth/register").status_code == 404


def test_hosted_validates_server_side_runtime_identity():
    from unittest.mock import MagicMock

    settings = DatabaseSettings(
        host="mysql.railway.internal",
        name="foodbridge_showcase",
        user="foodbridge_app",
        password="synthetic-db-fixture",
    )
    database = Database(settings, hosted=True)
    database.engine.dispose()
    engine = MagicMock()
    database.engine = engine
    identity = (
        engine.connect.return_value.__enter__.return_value.exec_driver_sql.return_value
    )
    identity.one.return_value = ("foodbridge_showcase", "foodbridge_migrate@%")
    assert not database.is_ready()
    identity.one.return_value = ("foodbridge_showcase", "foodbridge_app@%")
    assert database.is_ready()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("MIGRATION_DB_HOST", "127.0.0.1"),
        ("MIGRATION_DB_NAME", "foodbridge_test"),
        ("MIGRATION_DB_USER", "foodbridge_app"),
        ("MIGRATION_DB_PORT", "3307"),
    ],
)
def test_rejects_incorrect_migration_target(hosted, monkeypatch, key, value):
    for field, setting in {
        "HOST": "mysql.railway.internal",
        "NAME": "foodbridge_showcase",
        "USER": "foodbridge_migrate",
        "PASSWORD": "synthetic-migration-fixture",
    }.items():
        monkeypatch.setenv(f"MIGRATION_DB_{field}", setting)
    assert load_showcase_database_settings(migration=True).user == "foodbridge_migrate"
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError, match="dedicated private"):
        load_showcase_database_settings(migration=True)


def test_hosted_migration_cli_allows_only_forward_operations(monkeypatch):
    upgrade = Mock()
    monkeypatch.setattr(command, "upgrade", upgrade)
    assert migrate_showcase.main(["upgrade"]) == 0
    config, target = upgrade.call_args.args
    assert target == "head"
    assert config.cmd_opts.x == ["target=showcase"]
    assert config.attributes["showcase_forward_only"] is True
    with pytest.raises(SystemExit):
        migrate_showcase.main(["downgrade"])


def test_alembic_direct_showcase_target_rejects_downgrades():
    config = Config(
        str(Path(__file__).resolve().parents[1] / "alembic.ini"),
        cmd_opts=Namespace(x=["target=showcase"]),
    )
    with pytest.raises(SystemExit, match="migrate_showcase"):
        command.downgrade(config, "base")


def test_admin_cli_requires_explicit_hosted_selection(hosted, monkeypatch):
    monkeypatch.setattr(create_admin, "read_password", lambda: "a-synthetic-password")
    provision = Mock(return_value=Mock(id="fixture"))
    monkeypatch.setattr(create_admin, "provision_admin", provision)
    arguments = ["--email", "admin@example.invalid", "--display-name", "Fixture admin"]
    assert create_admin.main(arguments) == 1
    provision.assert_not_called()
    assert create_admin.main([*arguments, "--hosted"]) == 0
    assert provision.call_args.kwargs == {"hosted": True}


def test_maintenance_runs_on_activity_and_after_restart(monkeypatch):
    now = Mock(return_value=0)
    monkeypatch.setattr("app.services.maintenance.monotonic", now)
    run = Mock()
    monkeypatch.setattr("app.services.maintenance.run_maintenance", run)
    database = Mock()
    maintenance = RequestMaintenance(database)
    run.assert_not_called()
    maintenance.run_if_due()
    maintenance.run_if_due()
    assert run.call_count == 1
    now.return_value = 61
    maintenance.run_if_due()
    assert run.call_count == 2
    RequestMaintenance(database).run_if_due()
    assert run.call_count == 3

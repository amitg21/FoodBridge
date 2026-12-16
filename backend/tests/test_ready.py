from unittest.mock import Mock

import pymysql
import pytest
from fastapi.testclient import TestClient

from app.core.database import Database
from app.main import app


def assert_unavailable(
    client: TestClient, message: str = "Database is unavailable."
) -> None:
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["request_id"]
    assert error == {
        "code": "DEPENDENCY_UNAVAILABLE",
        "message": message,
        "details": [],
        "request_id": error["request_id"],
    }


def test_readiness_requires_configuration() -> None:
    with TestClient(app) as client:
        assert_unavailable(client)
        assert client.get("/api/v1/health").json() == {"status": "ok"}


@pytest.fixture
def configured_app_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_NAME", "foodbridge_dev")
    monkeypatch.setenv("DB_USER", "foodbridge_app")
    monkeypatch.setenv("DB_PASSWORD", "fake-unit-value")


def test_readiness_success(
    configured_app_database: None,
    configured_auth_secret: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Database, "is_ready", lambda self: True)
    with TestClient(app) as client:
        response = client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_liveness_during_connection_failure(
    configured_app_database: None,
    configured_auth_secret: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connect = Mock(
        side_effect=pymysql.err.OperationalError(2003, "internal connection detail")
    )
    monkeypatch.setattr(pymysql, "connect", connect)

    with TestClient(app) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        connect.assert_not_called()
        assert_unavailable(client)
        connect.assert_called_once()
        assert client.get("/api/v1/health").status_code == 200


@pytest.mark.parametrize("jwt_secret", [None, "weak-secret"])
def test_health_is_live_when_auth_configuration_is_unavailable(
    configured_app_database: None,
    monkeypatch: pytest.MonkeyPatch,
    jwt_secret: str | None,
) -> None:
    if jwt_secret is not None:
        monkeypatch.setenv("JWT_SECRET", jwt_secret)
    monkeypatch.setattr(Database, "is_ready", lambda self: True)
    with TestClient(app) as client:
        assert_unavailable(client, "Authentication is unavailable.")
        assert client.get("/api/v1/health").json() == {"status": "ok"}
        response = client.get("/api/v1/users/me")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"


def test_local_client_checks_schema_and_handover_readiness(
    configured_app_database: None,
    configured_auth_secret: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FOODBRIDGE_DEMO_MODE", "true")
    monkeypatch.setenv("OTP_SECRET", "invalid-test-secret")
    monkeypatch.setattr(Database, "is_ready", lambda self: True)
    monkeypatch.setattr(Database, "schema_is_current", lambda self: False)
    with TestClient(
        app, base_url="http://localhost", client=("127.0.0.1", 50000)
    ) as client:
        assert_unavailable(client, "The database schema needs to be updated.")
        monkeypatch.setattr(Database, "schema_is_current", lambda self: True)
        assert_unavailable(client, "Pickup confirmation is unavailable.")
        assert client.get("/api/v1/health").status_code == 200
        forwarded = client.get(
            "/api/v1/users/me", headers={"X-Forwarded-Host": "example.invalid"}
        )
        assert forwarded.status_code == 404

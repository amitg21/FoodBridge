from unittest.mock import Mock

import pymysql
import pytest
from fastapi.testclient import TestClient

from app.core.database import Database
from app.main import app


def assert_unavailable(client: TestClient) -> None:
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["request_id"]
    assert error == {
        "code": "DEPENDENCY_UNAVAILABLE",
        "message": "Database is unavailable.",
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
    configured_app_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Database, "is_ready", lambda self: True)
    with TestClient(app) as client:
        response = client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_liveness_during_connection_failure(
    configured_app_database: None, monkeypatch: pytest.MonkeyPatch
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

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def test_health_is_public_and_returns_liveness(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"status": "ok"}


def test_health_requires_the_api_prefix(client: TestClient) -> None:
    assert client.get("/health").status_code == 404


def test_health_rejects_post(client: TestClient) -> None:
    assert client.post("/api/v1/health").status_code == 405

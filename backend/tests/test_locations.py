from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.auth import get_current_user, handle_auth_error
from app.api.v1.organisations import get_organisations, legacy_locations_router, router
from app.core.auth_security import AuthError
from app.main import app
from app.schemas.organisations import LocationFilters, LocationPage, LocationSummary

PATH = "/api/v1/locations"
ACTOR = str(uuid4())
LOCATION = uuid4()


def assert_error(response, status, code):
    assert response.status_code == status
    assert response.headers["Cache-Control"] == "no-store"
    error = response.json()["error"]
    assert set(error) == {"code", "message", "details", "request_id"}
    assert error["code"] == code
    assert error["details"] == []


@pytest.fixture
def contract():
    api = FastAPI()
    api.add_exception_handler(AuthError, handle_auth_error)
    api.include_router(router, prefix="/api/v1")
    api.include_router(legacy_locations_router, prefix="/api/v1")
    api.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=ACTOR)
    calls = []

    def fetch(actor_id, filters):
        calls.append((actor_id, filters))
        return LocationPage(
            items=[LocationSummary(id=LOCATION, label="Synthetic site")],
            limit=filters.limit,
            offset=filters.offset,
            total=1,
        )

    with TestClient(api) as client:
        api.dependency_overrides[get_organisations] = lambda: SimpleNamespace(
            list_locations=fetch
        )
        yield api, client, calls


@pytest.mark.parametrize(
    "query,limit,offset",
    [("", 20, 0), ("?limit=1&offset=0", 1, 0), ("?limit=100&offset=10000", 100, 10000)],
)
def test_location_page_contract(contract, query, limit, offset):
    _, client, calls = contract
    response = client.get(PATH + query)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {
        "items": [{"id": str(LOCATION), "label": "Synthetic site"}],
        "limit": limit,
        "offset": offset,
        "total": 1,
    }
    assert calls == [(ACTOR, LocationFilters(limit=limit, offset=offset))]


@pytest.mark.parametrize(
    "query",
    [
        "limit=0",
        "limit=101",
        "limit=1.0",
        "limit=1e1",
        "limit=%2B1",
        "limit=%201",
        "limit=",
        "limit=true",
        "limit=%D9%A1",
        "limit=" + "9" * 100,
        "offset=-1",
        "offset=10001",
        "offset=0.0",
        "offset=",
        "offset=noise",
        "limit=2&limit=2",
        "limit=2&limit=3",
        "limit=malformed&limit=1",
        "offset=0&offset=0",
        "offset=1&offset=2",
        "q=private-needle",
        "organisation_id=private-needle",
        "organisation_id=",
    ],
)
def test_rejects_invalid_or_repeated_query_before_calling_service(contract, query):
    _, client, calls = contract
    response = client.get(f"{PATH}?{query}")
    assert_error(response, 422, "INVALID_INPUT")
    assert "private-needle" not in response.text
    assert "malformed" not in response.text
    assert calls == []


def test_database_errors_are_sanitized(contract):
    api, client, _ = contract

    def unavailable(_actor_id, _filters):
        raise SQLAlchemyError("private database fixture")

    api.dependency_overrides[get_organisations] = lambda: SimpleNamespace(
        list_locations=unavailable
    )
    response = client.get(PATH)
    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert "private database fixture" not in response.text


def test_location_openapi_preserves_existing_routes():
    assert PATH not in app.openapi()["paths"]
    archive = FastAPI()
    archive.include_router(legacy_locations_router, prefix="/api/v1")
    spec = archive.openapi()
    assert set(spec["paths"][PATH]) == {"get", "post"}
    assert set(spec["paths"][PATH + "/{location_id}"]) == {"get", "patch"}
    collection = spec["paths"][PATH]["get"]
    assert collection["security"]
    parameters = {item["name"]: item for item in collection["parameters"]}
    assert set(parameters) == {"limit", "offset", "real_only"}
    assert parameters["real_only"]["required"] is False
    assert parameters["real_only"]["schema"]["default"] is False
    schemas = spec["components"]["schemas"]
    assert set(schemas["LocationSummary"]["properties"]) == {"id", "label"}
    assert set(schemas["LocationView"]["properties"]) == {
        "id",
        "organisation_id",
        "label",
        "address_private",
        "latitude",
        "longitude",
    }

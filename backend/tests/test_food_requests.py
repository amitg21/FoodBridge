from datetime import UTC, datetime, timedelta
from decimal import Decimal
from json import dumps, loads
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pymysql.err import IntegrityError as MySQLIntegrityError
from sqlalchemy.exc import IntegrityError

from app.api.v1.auth import get_current_user, handle_auth_error
from app.api.v1.food_requests import get_food_requests, router
from app.core.auth_security import AuthError
from app.main import app
from app.schemas.food_requests import (
    FoodRequestCancelled,
    FoodRequestCreated,
    FoodRequestDetail,
    FoodRequestPage,
)
from app.schemas.supply_demand import FoodRequestCreate, load_request_object
from app.services.food_requests import is_slot_violation

PATH = "/api/v1/requests"
NOW = datetime(2035, 1, 1, 12, 0, 0, 123456, tzinfo=UTC)
LOCATION = str(uuid4())
TARGET = uuid4()


def payload(location=LOCATION):
    return {
        "location_id": location,
        "requested_servings": 20,
        "capacity_servings": 12,
        "urgency": "HIGH",
        "accepted_categories": ["FRESH_PRODUCE", "COOKED_VEG"],
        "supported_storage": ["CHILLED", "AMBIENT"],
        "excluded_allergens": ["MILK", "EGG"],
        "availability_start": (NOW - timedelta(hours=1)).isoformat(),
        "availability_end": (NOW + timedelta(days=2)).isoformat(),
        "max_distance_km": 1,
    }


def assert_error(response, status, code):
    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == code
    assert error["details"] == []
    assert set(error) == {"code", "message", "details", "request_id"}
    assert response.headers["Cache-Control"] == "no-store"


def projection(data):
    return FoodRequestDetail(
        **data,
        id=TARGET,
        recipient_org_id=TARGET,
        reserved_servings=0,
        completed_servings=0,
        remaining_capacity_servings=data["capacity_servings"],
        availability_elapsed=False,
        availability_not_started=False,
        lifecycle="OPEN",
        created_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture
def contract():
    api = FastAPI()
    api.add_exception_handler(AuthError, handle_auth_error)
    api.include_router(router, prefix="/api/v1")
    calls = []

    def create(_actor, _key, data):
        calls.append(data)
        return FoodRequestCreated(id=TARGET, created_at=NOW), False

    def update(_actor, _id, patch):
        calls.append(patch)
        return projection(payload() | patch.model_dump(exclude_unset=True))

    def list_requests(_actor, filters):
        return FoodRequestPage(
            items=[projection(payload())],
            limit=filters.limit,
            offset=filters.offset,
            total=1,
        )

    def get(_actor, _target):
        return projection(payload())

    def cancel(_actor, target, _key):
        return FoodRequestCancelled(id=target, cancelled_at=NOW), False

    service = SimpleNamespace(
        create=create, update=update, list=list_requests, get=get, cancel=cancel
    )
    api.dependency_overrides[get_food_requests] = lambda: service
    api.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=str(TARGET))
    with TestClient(api) as client:
        yield client, calls


def submit(client, method, body):
    path = PATH if method == "POST" else f"{PATH}/{TARGET}"
    return client.request(
        method,
        path,
        content=body,
        headers={
            "content-type": "application/json",
            "Idempotency-Key": "synthetic-key",
        },
    )


def distance_body(method, token):
    body = payload() if method == "POST" else {}
    return dumps(body | {"max_distance_km": None}).replace("null", token)


@pytest.mark.parametrize("method", ["POST", "PATCH"])
@pytest.mark.parametrize(
    "token",
    [
        '"1"',
        "true",
        "null",
        "0",
        "-1",
        "0.0001",
        "100000",
        "99999.9991",
        "1.0000",
        "1.00000000000000001",
        "10001e-4",
        "NaN",
        "Infinity",
        "-Infinity",
        "1e99999999",
        "1e-99999999",
        "0e99999999",
        "1e9999999999999999999999999",
        "9" * 5000,
    ],
)
def test_route_rejects_invalid_distances_without_rounding(contract, method, token):
    client, calls = contract
    assert_error(
        submit(client, method, distance_body(method, token)), 422, "INVALID_INPUT"
    )
    assert calls == []


@pytest.mark.parametrize("method,status", [("POST", 201), ("PATCH", 200)])
@pytest.mark.parametrize(
    "token", ["0.001", "99999.999", "1", "1.000", "1e0", "25e-3", "99999999e-3"]
)
def test_distance_routes_and_wire_values(contract, method, status, token):
    client, calls = contract
    response = submit(client, method, distance_body(method, token))
    assert response.status_code == status
    distance = calls[0].max_distance_km
    assert type(distance) is Decimal
    assert distance == Decimal(token)
    if method == "PATCH":
        assert loads(response.content, parse_float=Decimal, parse_int=Decimal)[
            "max_distance_km"
        ] == Decimal(token)
    else:
        assert response.headers["Location"] == f"{PATH}/{TARGET}"
        assert response.headers["Idempotency-Replayed"] == "false"


@pytest.mark.parametrize("method", ["POST", "PATCH"])
@pytest.mark.parametrize(
    "body",
    [
        b'{"max_distance_km":1,"max_distance_km":2}',
        b'{"extra":{"a":1,"a":2}}',
        b'{"max_distance_km":1,',
        b"null",
        b"[]",
        b"123",
        b'{"extra":"\xff"}',
        "[" * 1500 + "]" * 1500,
        b" " * 8193,
    ],
)
def test_invalid_json_and_body_limit(contract, method, body):
    client, calls = contract
    expected = (
        (413, "REQUEST_TOO_LARGE") if len(body) > 8192 else (422, "INVALID_INPUT")
    )
    assert_error(submit(client, method, body), *expected)
    assert calls == []


@pytest.mark.parametrize("method", ["POST", "PATCH"])
@pytest.mark.parametrize(
    "edits",
    [
        {"requested_servings": True},
        {"requested_servings": 1.0},
        {"requested_servings": "20"},
        {"requested_servings": 2147483648},
        {"capacity_servings": 0},
        {"urgency": "high"},
        {"urgency": None},
        {"accepted_categories": []},
        {"accepted_categories": ["BAKED_GOODS"] * 2},
        {"supported_storage": []},
        {"supported_storage": ["ambient"]},
        {"excluded_allergens": ["MILK", "MILK"]},
        {"excluded_allergens": None},
        {"availability_start": 0},
        {"availability_start": "2035-01-01T12:00:00"},
        {"availability_end": "2035-01-01T12:00:00.1234567Z"},
        {"recipient_org_id": LOCATION},
        {"open_slot": 1},
        {"reserved_servings": 0},
        {"completed_servings": 0},
        {"lifecycle": "OPEN"},
        {"updated_at": NOW.isoformat()},
    ],
)
def test_strict_request_fields_at_http_boundary(contract, method, edits):
    client, calls = contract
    base = payload() if method == "POST" else {}
    assert_error(submit(client, method, dumps(base | edits)), 422, "INVALID_INPUT")
    assert calls == []


@pytest.mark.parametrize(
    "body",
    ["null", "[]", '{"anything":1}', '{"x":1,"x":2}', '{"x":' + "1" * 5000 + "}"],
)
def test_cancel_requires_empty_json_object(contract, body):
    client, _ = contract
    response = client.post(
        f"{PATH}/{TARGET}/cancel", content=body, headers={"Idempotency-Key": "cancel"}
    )
    assert_error(response, 422, "INVALID_INPUT")


def test_list_detail_and_cancel_wire_contracts(contract):
    client, _ = contract
    page = client.get(PATH + "?limit=1&lifecycle=OPEN&urgency=HIGH")
    detail = client.get(f"{PATH}/{TARGET}")
    assert page.status_code == detail.status_code == 200
    assert page.json() == {
        "items": [detail.json()],
        "total": 1,
        "limit": 1,
        "offset": 0,
    }
    assert_error(client.get(PATH + "?urgency=high"), 422, "INVALID_INPUT")
    cancelled = client.post(
        f"{PATH}/{TARGET}/cancel", json={}, headers={"Idempotency-Key": "cancel"}
    )
    assert cancelled.status_code == 200
    assert cancelled.json() == {
        "id": str(TARGET),
        "lifecycle": "CANCELLED",
        "cancelled_at": "2035-01-01T12:00:00.123456Z",
    }
    assert cancelled.headers["Idempotency-Replayed"] == "false"
    for response in (page, detail, cancelled):
        assert response.headers["Cache-Control"] == "no-store"


def test_chunked_body_cap_applies_before_parsing(contract):
    client, _ = contract
    headers = {"Idempotency-Key": "oversize", "content-type": "application/json"}
    body = iter([b" " * 4096, b" " * 4096, b" "])
    assert_error(
        client.post(PATH, headers=headers, content=body), 413, "REQUEST_TOO_LARGE"
    )


def test_openapi_describes_the_actual_wire_contract():
    assert PATH not in app.openapi()["paths"]
    archive = FastAPI()
    archive.include_router(router, prefix="/api/v1")
    spec = archive.openapi()
    paths = spec["paths"]
    assert {
        path: set(verbs) for path, verbs in paths.items() if path.startswith(PATH)
    } == {
        PATH: {"get", "post"},
        f"{PATH}/{{request_id}}": {"get", "patch"},
        f"{PATH}/{{request_id}}/cancel": {"post"},
    }
    create = paths[PATH]["post"]
    patch = paths[f"{PATH}/{{request_id}}"]["patch"]
    for operation in (create, patch):
        body = operation["requestBody"]
        assert body["required"]
        schema = body["content"]["application/json"]["schema"]
        assert schema["additionalProperties"] is False
        assert schema["properties"]["max_distance_km"]["type"] == "number"
        assert schema["properties"]["max_distance_km"]["multipleOf"] == 0.001
    patch_schema = patch["requestBody"]["content"]["application/json"]["schema"]
    assert patch_schema["minProperties"] == 1
    assert "required" not in patch_schema
    assert "default" not in patch_schema["properties"]["max_distance_km"]
    assert set(create["responses"]["201"]["headers"]) == {
        "Location",
        "Idempotency-Replayed",
    }
    detail = spec["components"]["schemas"]["FoodRequestDetail"]
    assert detail["properties"]["max_distance_km"]["type"] == "number"
    assert detail["properties"]["supported_storage"]["uniqueItems"] is True


def test_raw_decoder_rejects_duplicate_nested_keys():
    with pytest.raises(ValueError, match="keys must be unique"):
        load_request_object('{"outer":{"code":1,"code":2}}')


def test_creation_validation_preserves_approved_minimum_storage_scale():
    sample = payload() | {
        "requested_servings": 2147483647,
        "capacity_servings": 2147483647,
    }
    validated = FoodRequestCreate.from_json_body(
        dumps(sample | {"max_distance_km": None}).replace("null", "0.001")
    )
    assert validated.capacity_servings == 2147483647
    assert validated.max_distance_km == Decimal("0.001")


@pytest.mark.parametrize(
    "errno,key,expected",
    [
        (1062, "uq_food_requests_open_slot", True),
        (1062, "food_requests.uq_food_requests_open_slot", True),
        (1062, "foodbridge_test.food_requests.uq_food_requests_open_slot", True),
        (1062, "another.uq_food_requests_open_slot", False),
        (1062, "pk_food_requests", False),
        (1062, "uq_food_requests_open_slot_other", False),
        (3819, "uq_food_requests_open_slot", False),
    ],
)
def test_named_slot_error_only(errno, key, expected):
    error = IntegrityError(
        None,
        None,
        MySQLIntegrityError(errno, f"Duplicate entry 'fixture' for key '{key}'"),
    )
    assert is_slot_violation(error) is expected

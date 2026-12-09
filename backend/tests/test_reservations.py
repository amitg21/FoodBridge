from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import Request, Response
from pydantic import ValidationError

from app.api.v1.donations import donation_key
from app.api.v1.reservations import get_reservations, reserve
from app.core.auth_security import AuthError
from app.main import app
from app.schemas.reservations import ReservationCreated, ReservationFilters, ReserveFood


def request(host: str, *, demo: bool, headers=()) -> Request:
    return Request(
        {
            "type": "http",
            "app": SimpleNamespace(state=SimpleNamespace(demo_mode=demo)),
            "client": (host, 8000),
            "headers": headers,
        }
    )


def test_reservation_service_requires_loopback_demo_request():
    for enabled, host in ((False, "127.0.0.1"), (True, "192.0.2.1")):
        service = get_reservations(
            SimpleNamespace(database=None), request(host, demo=enabled)
        )
        with pytest.raises(AuthError) as caught:
            service.list(str(uuid4()), ReservationFilters())
        assert caught.value.status == 404
    assert get_reservations(
        SimpleNamespace(database=None), request("::1", demo=True)
    ).demo_mode


def test_direct_reservation_routes_are_wired_to_the_application():
    path = "/api/v1/reservations"
    assert {
        route: set(operations)
        for route, operations in app.openapi()["paths"].items()
        if route.startswith(path)
    } == {
        path: {"get", "post"},
        f"{path}/{{pickup_id}}": {"get"},
        f"{path}/{{pickup_id}}/cancel": {"post"},
    }


def test_reserve_validates_quantity_key_and_safe_receipt():
    donation_id = str(uuid4())
    for quantity in (True, 0, -1, 1.5, "3", 2**31):
        with pytest.raises(ValidationError):
            ReserveFood.model_validate(
                {"donation_id": donation_id, "servings": quantity}
            )
    duplicate = request(
        "::1",
        demo=True,
        headers=((b"idempotency-key", b"one"), (b"idempotency-key", b"two")),
    )
    with pytest.raises(AuthError) as caught:
        donation_key(duplicate, "one")
    assert caught.value.status == 422

    reservation_id = uuid4()
    user = SimpleNamespace(id=str(uuid4()))

    def create(actor, payload, key):
        assert (actor, str(payload.donation_id), payload.servings, key) == (
            user.id,
            donation_id,
            4,
            "fixture",
        )
        return ReservationCreated(
            id=reservation_id, created_at=datetime.now(UTC)
        ), False

    response = Response()
    data = ReserveFood.model_validate({"donation_id": donation_id, "servings": 4})
    receipt = reserve(data, user, "fixture", SimpleNamespace(create=create), response)
    assert response.headers["Location"] == f"/api/v1/reservations/{reservation_id}"
    assert response.headers["Idempotency-Replayed"] == "false"
    assert set(receipt.model_dump()) == {"id", "lifecycle", "created_at"}

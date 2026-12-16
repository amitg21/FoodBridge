from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import Request, Response
from pydantic import ValidationError

from app.api.v1.donations import donation_key
from app.api.v1.reservations import (
    get_reservation_otp,
    get_reservations,
    reserve,
    verify_otp,
)
from app.core.auth_security import AuthError
from app.core.config import OtpSettings
from app.main import app
from app.schemas.reservation_otp import ReservationCompleted, VerifyReservationOtp
from app.schemas.reservations import ReservationCreated, ReservationFilters, ReserveFood


def request(host: str, *, demo: bool, headers=()) -> Request:
    return Request(
        {
            "type": "http",
            "app": SimpleNamespace(state=SimpleNamespace(demo_mode=demo)),
            "client": (host, 8000),
            "headers": (
                (b"host", (f"[{host}]" if ":" in host else host).encode()),
                *headers,
            ),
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
        f"{path}/{{pickup_id}}/directions": {"get"},
        f"{path}/{{pickup_id}}/otp": {"get"},
        f"{path}/{{pickup_id}}/otp/issue": {"post"},
        f"{path}/{{pickup_id}}/otp/verify": {"post"},
    }


def test_reserve_rejects_quantities_and_preserves_key_and_safe_receipt():
    donation_id = str(uuid4())
    for quantity in (True, 0, 4, -1, 1.5, "3", 2**31):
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
        assert (actor, str(payload.donation_id), key) == (
            user.id,
            donation_id,
            "fixture",
        )
        return ReservationCreated(
            id=reservation_id, created_at=datetime.now(UTC)
        ), False

    response = Response()
    data = ReserveFood.model_validate({"donation_id": donation_id})
    receipt = reserve(data, user, "fixture", SimpleNamespace(create=create), response)
    assert response.headers["Location"] == f"/api/v1/reservations/{reservation_id}"
    assert response.headers["Idempotency-Replayed"] == "false"
    assert set(receipt.model_dump()) == {"id", "lifecycle", "created_at"}


def test_otp_requires_a_configured_key_and_preserves_leading_zeroes(monkeypatch):
    from base64 import urlsafe_b64encode

    with pytest.raises(ValidationError):
        OtpSettings()
    key = bytes(range(32))
    monkeypatch.setenv("OTP_SECRET", urlsafe_b64encode(key).decode().rstrip("="))
    assert OtpSettings().key() == key
    assert OtpSettings().key() == key
    pickup_id = uuid4()
    code = VerifyReservationOtp(issuance_id=uuid4(), code="000049")
    assert code.code.get_secret_value() == "000049"
    assert "000049" not in repr(code)
    for invalid in (49, "00049", "００００４９", "000049\n"):
        with pytest.raises(ValidationError):
            VerifyReservationOtp.model_validate(
                {"issuance_id": uuid4(), "code": invalid}
            )
    unavailable = get_reservation_otp(
        SimpleNamespace(database=None), request("192.0.2.1", demo=True)
    )
    with pytest.raises(AuthError) as denied:
        unavailable.status("fixture", pickup_id)
    assert denied.value.status == 404


def test_verify_route_maps_committed_failure_and_marks_receipt_replay():
    pickup_id = uuid4()
    user = SimpleNamespace(id=str(uuid4()))
    body = VerifyReservationOtp(issuance_id=uuid4(), code="000049")
    response = Response()
    with pytest.raises(AuthError) as denied:
        verify_otp(
            pickup_id,
            body,
            user,
            "operation",
            SimpleNamespace(
                verify=lambda *_: (AuthError(422, "OTP_INVALID", "Incorrect"), False)
            ),
            response,
        )
    assert denied.value.code == "OTP_INVALID"
    receipt = ReservationCompleted(id=pickup_id, completed_at=datetime.now(UTC))
    assert (
        verify_otp(
            pickup_id,
            body,
            user,
            "operation",
            SimpleNamespace(verify=lambda *_: (receipt, True)),
            response,
        )
        is receipt
    )
    assert response.headers["Idempotency-Replayed"] == "true"

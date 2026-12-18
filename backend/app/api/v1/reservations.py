from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.v1 import showcase_workflow
from app.api.v1.auth import Authentication, AuthRoute, CurrentUser
from app.api.v1.donations import DonationKey
from app.core.auth_security import AuthError
from app.schemas.donations import CancelDonation
from app.schemas.geography import PickupDirections
from app.schemas.reservation_otp import (
    IssueReservationOtp,
    ReservationCompleted,
    ReservationOtpIssued,
    ReservationOtpStatus,
    VerifyReservationOtp,
)
from app.schemas.reservations import (
    PartnerReservationDetail,
    ReservationCancelled,
    ReservationCreated,
    ReservationDetail,
    ReservationFilters,
    ReservationPage,
    ReserveFood,
)
from app.services.reservation_otp import ReservationOtpService
from app.services.reservations import ReservationService


class ReservationRoute(AuthRoute):
    unavailable_message = "Pickup service is unavailable."


router = APIRouter(tags=["reservations"], route_class=ReservationRoute)


def get_reservations(auth: Authentication, request: Request) -> ReservationService:
    return ReservationService(auth.database, demo_mode=showcase_workflow(request))


Reservations = Annotated[ReservationService, Depends(get_reservations)]
Filters = Annotated[ReservationFilters, Query()]


def get_reservation_otp(
    auth: Authentication, request: Request
) -> ReservationOtpService:
    return ReservationOtpService(
        auth.database,
        getattr(request.app.state, "otp_key", None),
        demo_mode=showcase_workflow(request),
    )


ReservationOtp = Annotated[ReservationOtpService, Depends(get_reservation_otp)]


@router.post("/reservations", status_code=201)
def reserve(
    body: ReserveFood,
    user: CurrentUser,
    key: DonationKey,
    service: Reservations,
    response: Response,
) -> ReservationCreated:
    receipt, replayed = service.create(user.id, body, key)
    response.headers["Location"] = f"/api/v1/reservations/{receipt.id}"
    response.headers["Idempotency-Replayed"] = "true" if replayed else "false"
    return receipt


@router.get("/reservations")
def list_pickups(
    filters: Filters, user: CurrentUser, service: Reservations
) -> ReservationPage:
    return service.list(user.id, filters)


@router.get("/reservations/{pickup_id}")
def get_pickup(
    pickup_id: UUID, user: CurrentUser, service: Reservations
) -> ReservationDetail:
    return service.get(user.id, pickup_id)


@router.get("/reservations/{pickup_id}/directions")
def get_directions(
    pickup_id: UUID, user: CurrentUser, service: Reservations
) -> PickupDirections:
    return service.directions(user.id, pickup_id)


@router.post("/reservations/{pickup_id}/cancel")
def cancel_pickup(
    pickup_id: UUID,
    _body: CancelDonation,
    user: CurrentUser,
    key: DonationKey,
    service: Reservations,
    response: Response,
) -> ReservationCancelled:
    receipt, replayed = service.cancel(user.id, pickup_id, key)
    response.headers["Idempotency-Replayed"] = "true" if replayed else "false"
    return receipt


@router.get("/donations/{donation_id}/reservations")
def donation_pickups(
    donation_id: UUID, filters: Filters, user: CurrentUser, service: Reservations
) -> ReservationPage:
    return service.list(user.id, filters, donation_id)


@router.get("/donations/{donation_id}/reservations/{pickup_id}")
def donation_pickup(
    donation_id: UUID, pickup_id: UUID, user: CurrentUser, service: Reservations
) -> PartnerReservationDetail:
    return service.donor_detail(user.id, donation_id, pickup_id)


@router.get("/reservations/{pickup_id}/otp")
def otp_status(
    pickup_id: UUID, user: CurrentUser, service: ReservationOtp
) -> ReservationOtpStatus:
    return service.status(user.id, pickup_id)


@router.post("/reservations/{pickup_id}/otp/issue")
def issue_otp(
    pickup_id: UUID,
    body: IssueReservationOtp,
    user: CurrentUser,
    key: DonationKey,
    service: ReservationOtp,
    response: Response,
) -> ReservationOtpIssued:
    receipt, replayed = service.issue(user.id, pickup_id, body, key)
    response.headers["Idempotency-Replayed"] = "true" if replayed else "false"
    return receipt


@router.post("/reservations/{pickup_id}/otp/verify")
def verify_otp(
    pickup_id: UUID,
    body: VerifyReservationOtp,
    user: CurrentUser,
    key: DonationKey,
    service: ReservationOtp,
    response: Response,
) -> ReservationCompleted:
    receipt, replayed = service.verify(user.id, pickup_id, body, key)
    if isinstance(receipt, AuthError):
        raise receipt
    response.headers["Idempotency-Replayed"] = "true" if replayed else "false"
    return receipt

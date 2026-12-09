from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.v1.auth import Authentication, AuthRoute, CurrentUser
from app.api.v1.donations import DonationKey, local_demo
from app.schemas.donations import CancelDonation
from app.schemas.reservations import (
    ReservationCancelled,
    ReservationCreated,
    ReservationDetail,
    ReservationFilters,
    ReservationPage,
    ReserveFood,
)
from app.services.reservations import ReservationService


class ReservationRoute(AuthRoute):
    unavailable_message = "Pickup service is unavailable."


router = APIRouter(tags=["reservations"], route_class=ReservationRoute)


def get_reservations(auth: Authentication, request: Request) -> ReservationService:
    return ReservationService(auth.database, demo_mode=local_demo(request))


Reservations = Annotated[ReservationService, Depends(get_reservations)]
Filters = Annotated[ReservationFilters, Query()]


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

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.v1.auth import Authentication, AuthRoute, CurrentUser
from app.api.v1.organisations import IdempotencyHeader
from app.schemas.donations import (
    CancelDonation,
    DonationCancelled,
    DonationCreated,
    DonationDetail,
    DonationFilters,
    DonationPage,
    DonationPatch,
)
from app.schemas.supply_demand import DonationCreate
from app.services.donations import DonationService, invalid_input


class DonationRoute(AuthRoute):
    unavailable_message = "Donation service is unavailable."


router = APIRouter(prefix="/donations", tags=["donations"], route_class=DonationRoute)


def get_donations(auth: Authentication) -> DonationService:
    return DonationService(auth.database)


def donation_key(request: Request, key: IdempotencyHeader) -> str:
    if len(request.headers.getlist("Idempotency-Key")) != 1:
        raise invalid_input()
    return key


Donations = Annotated[DonationService, Depends(get_donations)]
DonationKey = Annotated[str, Depends(donation_key)]


@router.post("", status_code=201)
def create_donation(
    body: DonationCreate,
    user: CurrentUser,
    key: DonationKey,
    service: Donations,
    response: Response,
) -> DonationCreated:
    receipt, replayed = service.create(user.id, key, body)
    response.headers["Location"] = f"/api/v1/donations/{receipt.id}"
    response.headers["Idempotency-Replayed"] = "true" if replayed else "false"
    return receipt


@router.get("")
def list_donations(
    filters: Annotated[DonationFilters, Query()], user: CurrentUser, service: Donations
) -> DonationPage:
    return service.list(user.id, filters)


@router.get("/{donation_id}")
def get_donation(
    donation_id: UUID, user: CurrentUser, service: Donations
) -> DonationDetail:
    return service.get(user.id, donation_id)


@router.patch("/{donation_id}")
def patch_donation(
    donation_id: UUID, body: DonationPatch, user: CurrentUser, service: Donations
) -> DonationDetail:
    return service.update(user.id, donation_id, body)


@router.post("/{donation_id}/cancel")
def cancel_donation(
    donation_id: UUID,
    _body: CancelDonation,
    user: CurrentUser,
    key: DonationKey,
    service: Donations,
    response: Response,
) -> DonationCancelled:
    receipt, replayed = service.cancel(user.id, donation_id, key)
    response.headers["Idempotency-Replayed"] = "true" if replayed else "false"
    return receipt

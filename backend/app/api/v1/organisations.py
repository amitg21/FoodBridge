from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api.v1 import local_demo, showcase_workflow
from app.api.v1.auth import Authentication, AuthRoute, CurrentUser
from app.core.auth_security import AuthError
from app.schemas.geography import (
    OwnedLocationGeography,
    PinAssignment,
    RealPinAssignment,
    VerificationSubmissionResult,
    VerificationSubmissionView,
)
from app.schemas.organisations import (
    LocationCreate,
    LocationFilters,
    LocationPage,
    LocationPatch,
    LocationView,
    OrganisationContact,
    OrganisationContactDetails,
    OrganisationCreate,
    OrganisationPatch,
    OrganisationView,
    OwnOrganisationView,
    SavedPrimaryLocation,
    VerificationQueue,
    VerificationRequest,
    VerificationResult,
    VerificationSubmission,
)
from app.services.organisations import OrganisationService, not_found


class OrganisationRoute(AuthRoute):
    unavailable_message = "Organisation service is unavailable."


router = APIRouter(tags=["organisations"], route_class=OrganisationRoute)
legacy_locations_router = APIRouter(
    tags=["archived location compatibility"], route_class=OrganisationRoute
)


def get_organisations(auth: Authentication) -> OrganisationService:
    return OrganisationService(auth.database)


Organisations = Annotated[OrganisationService, Depends(get_organisations)]
IdempotencyHeader = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9._~-]+$",
    ),
]


@router.get("/users/me/organisation")
def get_own_organisation(
    user: CurrentUser, service: Organisations
) -> OwnOrganisationView | None:
    return service.get_own(user.id)


@router.post("/organisations", status_code=201)
def create_organisation(
    body: OrganisationCreate, user: CurrentUser, service: Organisations
) -> OrganisationView:
    return service.create(user.id, body)


@router.get("/organisations/verification-queue")
def list_verification_queue(
    user: CurrentUser,
    service: Organisations,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> VerificationQueue:
    return service.verification_queue(user.id, limit, offset)


@router.get("/organisations/{organisation_id}")
def get_organisation(
    organisation_id: UUID, user: CurrentUser, service: Organisations
) -> OrganisationView:
    return service.get(user.id, organisation_id)


@router.patch("/organisations/{organisation_id}")
def update_organisation(
    organisation_id: UUID,
    body: OrganisationPatch,
    user: CurrentUser,
    service: Organisations,
) -> OrganisationView:
    return service.update(user.id, organisation_id, body)


@router.get("/organisations/{organisation_id}/contact")
def get_contact(
    organisation_id: UUID, user: CurrentUser, service: Organisations
) -> OrganisationContactDetails:
    return service.contact(user.id, organisation_id)


@router.patch("/organisations/{organisation_id}/contact")
def update_contact(
    organisation_id: UUID,
    body: OrganisationContact,
    user: CurrentUser,
    service: Organisations,
) -> OrganisationContactDetails:
    return service.contact(user.id, organisation_id, body)


@router.get("/organisations/{organisation_id}/primary-location")
def get_primary_location(
    organisation_id: UUID, user: CurrentUser, service: Organisations
) -> SavedPrimaryLocation | None:
    return service.get_primary_location(user.id, organisation_id)


@router.post("/organisations/{organisation_id}/verify")
def verify_organisation(
    organisation_id: UUID,
    body: VerificationRequest,
    key: IdempotencyHeader,
    user: CurrentUser,
    service: Organisations,
) -> VerificationResult:
    return service.verify(user.id, organisation_id, key, body)


@router.get("/organisations/{organisation_id}/verification-submission")
def get_verification_submission(
    organisation_id: UUID,
    user: CurrentUser,
    service: Organisations,
) -> VerificationSubmissionView:
    return service.get_verification_submission(user.id, organisation_id)


@router.post("/organisations/{organisation_id}/verification-submissions")
def submit_verification(
    organisation_id: UUID,
    body: VerificationSubmission,
    key: IdempotencyHeader,
    user: CurrentUser,
    service: Organisations,
    request: Request,
    response: Response,
) -> VerificationSubmissionResult:
    if isinstance(
        body.fixture, (PinAssignment, RealPinAssignment)
    ) and not showcase_workflow(request):
        raise not_found()
    if len(request.headers.getlist("Idempotency-Key")) != 1:
        raise AuthError(422, "INVALID_INPUT", "Invalid request input.")
    receipt, replay = service.submit_verification(user.id, organisation_id, key, body)
    response.headers["Idempotency-Replayed"] = "true" if replay else "false"
    return receipt


@legacy_locations_router.get("/locations")
def list_locations(
    user: CurrentUser,
    filters: Annotated[LocationFilters, Query()],
    request: Request,
    service: Organisations,
) -> LocationPage:
    if any(
        len(request.query_params.getlist(field)) > 1
        for field in ("limit", "offset", "real_only")
    ):
        raise AuthError(422, "INVALID_INPUT", "Invalid request input.")
    return service.list_locations(user.id, filters)


@legacy_locations_router.post("/locations", status_code=201)
def create_location(
    body: LocationCreate, user: CurrentUser, service: Organisations, request: Request
) -> LocationView:
    if isinstance(body.fixture, (PinAssignment, RealPinAssignment)) and not local_demo(
        request
    ):
        raise not_found()
    return service.create_location(user.id, body)


@legacy_locations_router.get("/locations/{location_id}")
def get_location(
    location_id: UUID, user: CurrentUser, service: Organisations
) -> LocationView:
    return service.get_location(user.id, location_id)


@legacy_locations_router.get("/locations/{location_id}/geography")
def get_location_geography(
    location_id: UUID,
    user: CurrentUser,
    service: Organisations,
) -> OwnedLocationGeography:
    return service.get_location_geography(user.id, location_id)


@legacy_locations_router.patch("/locations/{location_id}")
def update_location(
    location_id: UUID,
    body: LocationPatch,
    user: CurrentUser,
    service: Organisations,
    request: Request,
) -> LocationView:
    if isinstance(body.fixture, (PinAssignment, RealPinAssignment)) and not local_demo(
        request
    ):
        raise not_found()
    return service.update_location(user.id, location_id, body)

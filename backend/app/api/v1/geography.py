from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.api.v1 import local_demo, showcase_workflow
from app.api.v1.auth import Authentication, AuthRoute, CurrentUser
from app.core.auth_security import AuthError
from app.schemas.geography import (
    FixtureChoice,
    GeographicPageFilters,
    GeographyCatalog,
    GeoId,
    PlaceSearchResult,
    RecipientOrganisationCard,
    RecipientOrganisationPage,
)
from app.services.geography_discovery import RecipientDiscovery
from app.services.geography_places import catalog, fixtures
from app.services.organisations import active_actor, forbidden, not_found
from app.services.place_search import search_places


class GeographyRoute(AuthRoute):
    unavailable_message = "Geography service is unavailable."


router = APIRouter(tags=["geography"], route_class=GeographyRoute)


def reject_duplicate_filters(request: Request) -> None:
    if any(
        len(request.query_params.getlist(field)) > 1 for field in request.query_params
    ):
        raise AuthError(422, "INVALID_INPUT", "Invalid request input.")


@router.get("/geography/catalog")
def get_catalog(
    user: CurrentUser, auth: Authentication, request: Request
) -> GeographyCatalog:
    if not local_demo(request):
        raise not_found()
    with auth.database.sessions() as session:
        if active_actor(session, user.id).role not in {"DONOR", "RECIPIENT"}:
            raise forbidden()
        return catalog(session)


@router.get("/geography/place-search")
def place_search(
    query: Annotated[str, Query(min_length=2, max_length=100)],
    user: CurrentUser,
    request: Request,
) -> list[PlaceSearchResult]:
    if not showcase_workflow(request):
        raise not_found()
    if user.role not in {"DONOR", "RECIPIENT"}:
        raise forbidden()
    reject_duplicate_filters(request)
    term = " ".join(query.split())
    if len(term) < 2:
        raise AuthError(422, "INVALID_INPUT", "Enter a city or area to search.")
    return search_places(term)


@router.get("/geography/catalog/{city_id}/areas/{area_id}/fixture-sites")
def get_fixture_sites(
    city_id: GeoId,
    area_id: GeoId,
    user: CurrentUser,
    auth: Authentication,
    request: Request,
) -> list[FixtureChoice]:
    if not local_demo(request):
        raise not_found()
    with auth.database.sessions() as session:
        if active_actor(session, user.id).role not in {"DONOR", "RECIPIENT"}:
            raise forbidden()
        return fixtures(session, city_id, area_id)


@router.get("/discovery/recipient-organisations")
def discover_recipients(
    filters: Annotated[GeographicPageFilters, Query()],
    user: CurrentUser,
    auth: Authentication,
    request: Request,
) -> RecipientOrganisationPage:
    reject_duplicate_filters(request)
    return RecipientDiscovery(auth.database, demo_mode=showcase_workflow(request)).read(
        user.id, filters
    )


@router.get("/discovery/recipient-organisations/{recipient_id}")
def discover_recipient(
    recipient_id: UUID,
    filters: Annotated[GeographicPageFilters, Query()],
    user: CurrentUser,
    auth: Authentication,
    request: Request,
) -> RecipientOrganisationCard:
    reject_duplicate_filters(request)
    page = RecipientDiscovery(auth.database, demo_mode=showcase_workflow(request)).read(
        user.id,
        filters.model_copy(update={"limit": 1, "offset": 0}),
        recipient_id,
    )
    if not page.items:
        raise not_found()
    return page.items[0]

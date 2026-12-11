from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth_security import AuthError
from app.models import (
    GeoArea,
    GeoCity,
    GeoFixtureSite,
    Location,
    Organisation,
    OrganisationPrimaryLocation,
)
from app.schemas.geography import (
    CatalogArea,
    CatalogCity,
    FixtureAssignment,
    FixtureChoice,
    GeographyCatalog,
    GeoPoint,
    PrimaryGeography,
    VerificationSubmissionView,
)


def invalid_geography() -> AuthError:
    return AuthError(
        422, "INVALID_INPUT", "Choose a valid synthetic location or discovery area."
    )


def point(row: GeoCity | GeoArea | GeoFixtureSite) -> GeoPoint:
    return GeoPoint(latitude=float(row.latitude), longitude=float(row.longitude))


def fixture_for(session: Session, assignment: FixtureAssignment) -> GeoFixtureSite:
    site = session.scalar(
        select(GeoFixtureSite)
        .join(GeoArea, GeoArea.id == GeoFixtureSite.area_id)
        .where(
            GeoFixtureSite.id == assignment.site_id,
            GeoArea.id == assignment.area_id,
            GeoArea.city_id == assignment.city_id,
        )
    )
    if site is None or not site.address_private.strip():
        raise invalid_geography()
    return site


def assign_fixture(location: Location, site: GeoFixtureSite) -> None:
    location.geo_fixture_site_id = site.id
    location.address_private = site.address_private
    location.latitude = site.latitude
    location.longitude = site.longitude


def matches_fixture(location: Location, site: GeoFixtureSite) -> bool:
    return (
        location.geo_fixture_site_id == site.id
        and location.address_private == site.address_private
        and location.latitude == site.latitude
        and location.longitude == site.longitude
    )


def primary_area(
    session: Session, primary: OrganisationPrimaryLocation
) -> GeoArea | None:
    return session.scalar(
        select(GeoArea)
        .join(GeoFixtureSite, GeoFixtureSite.area_id == GeoArea.id)
        .join(Location, Location.geo_fixture_site_id == GeoFixtureSite.id)
        .where(
            Location.id == primary.location_id,
            Location.organisation_id == primary.organisation_id,
            Location.address_private == GeoFixtureSite.address_private,
            Location.latitude == GeoFixtureSite.latitude,
            Location.longitude == GeoFixtureSite.longitude,
        )
    )


def verification_submission_view(
    session: Session,
    organisation: Organisation,
    *,
    include_submitted_area: bool = False,
) -> VerificationSubmissionView:
    primary = session.get(OrganisationPrimaryLocation, organisation.id)
    if primary is None:
        return VerificationSubmissionView(
            review_state="LEGACY_UNMAPPED"
            if organisation.verification_status == "VERIFIED"
            else "NOT_SUBMITTED",
            verification_version=organisation.verification_version,
            primary=None,
        )
    area = (
        primary_area(session, primary)
        if include_submitted_area or primary.review_state == "APPROVED"
        else None
    )
    return VerificationSubmissionView(
        review_state=primary.review_state,
        verification_version=organisation.verification_version,
        primary=PrimaryGeography(
            city_id=area.city_id, area_id=area.id, area_label=area.label
        )
        if area
        else None,
    )


def catalog(session: Session) -> GeographyCatalog:
    cities = session.scalars(select(GeoCity).order_by(GeoCity.label, GeoCity.id)).all()
    areas = session.scalars(select(GeoArea).order_by(GeoArea.label, GeoArea.id)).all()
    by_city: dict[str, list[CatalogArea]] = {city.id: [] for city in cities}
    for area in areas:
        by_city[area.city_id].append(
            CatalogArea(id=area.id, label=area.label, anchor=point(area))
        )
    return GeographyCatalog(
        cities=[
            CatalogCity(
                id=city.id,
                label=city.label,
                region=city.region,
                centre=point(city),
                areas=by_city[city.id],
            )
            for city in cities
        ]
    )


def fixtures(session: Session, city_id: str, area_id: str) -> list[FixtureChoice]:
    area = session.get(GeoArea, area_id)
    if area is None or area.city_id != city_id:
        raise invalid_geography()
    sites = session.scalars(
        select(GeoFixtureSite)
        .where(GeoFixtureSite.area_id == area.id)
        .order_by(GeoFixtureSite.label, GeoFixtureSite.id)
    )
    return [
        FixtureChoice(
            id=site.id,
            label=site.label,
            address_private=site.address_private,
            point=point(site),
        )
        for site in sites
    ]

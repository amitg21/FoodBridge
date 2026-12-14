from decimal import Decimal
from hashlib import sha256
from math import floor

from sqlalchemy import and_, select
from sqlalchemy.dialects.mysql import insert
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
    REAL_GEOGRAPHY_ID,
    CatalogArea,
    CatalogCity,
    FixtureAssignment,
    FixtureChoice,
    GeographyCatalog,
    GeoPoint,
    LocationAssignment,
    PinAssignment,
    PrimaryGeography,
    RealPinAssignment,
    VerificationSubmissionView,
)

PIN_PREFIX = "pin-"
REAL_PIN_PREFIX = "pin-real-"
DEMO_PIN_RADIUS = Decimal("0.025")
PIN_GUIDANCE = "Simulated pickup at the selected pin."
REAL_PIN_GUIDANCE = "Simulated pickup at the selected real pin."
REAL_AREA_LABEL = "Approximate map area"
REAL_CELL_SCALE = 50


def invalid_geography() -> AuthError:
    return AuthError(
        422, "INVALID_INPUT", "Choose a valid synthetic location or discovery area."
    )


def point(row: GeoCity | GeoArea | GeoFixtureSite) -> GeoPoint:
    return GeoPoint(latitude=float(row.latitude), longitude=float(row.longitude))


def fixture_for(session: Session, assignment: FixtureAssignment) -> GeoFixtureSite:
    if assignment.site_id.startswith(PIN_PREFIX):
        raise invalid_geography()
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


def resolve_location(
    session: Session, organisation_id: str, assignment: LocationAssignment
) -> GeoFixtureSite:
    if isinstance(assignment, FixtureAssignment):
        return fixture_for(session, assignment)

    latitude, longitude = (
        assignment.latitude or Decimal(0),
        assignment.longitude or Decimal(0),
    )
    if isinstance(assignment, RealPinAssignment):
        area_id = REAL_GEOGRAPHY_ID
        if session.get(GeoArea, area_id) is None:
            session.execute(
                insert(GeoCity)
                .values(
                    id=area_id,
                    label="Real locations",
                    region="",
                    latitude=0,
                    longitude=0,
                )
                .on_duplicate_key_update(id=area_id)
            )
            session.execute(
                insert(GeoArea)
                .values(
                    id=area_id,
                    city_id=area_id,
                    label=REAL_AREA_LABEL,
                    latitude=0,
                    longitude=0,
                )
                .on_duplicate_key_update(id=area_id)
            )
    else:
        area_id = assignment.area_id
        area = session.get(GeoArea, area_id)
        if (
            area is None
            or area.city_id != assignment.city_id
            or area.id == REAL_GEOGRAPHY_ID
        ):
            raise invalid_geography()
        if assignment.source == "demo" and (
            abs(latitude - area.latitude) > DEMO_PIN_RADIUS
            or abs(longitude - area.longitude) > DEMO_PIN_RADIUS
        ):
            raise invalid_geography()

    # The organisation write lock serialises saves of the same owned pin.
    identity = f"{organisation_id}/{area_id}/{latitude:.6f}/{longitude:.6f}"
    digest = sha256(identity.encode()).hexdigest()[:30]
    site_id = f"{PIN_PREFIX}{assignment.source}-{digest}"
    site = session.get(GeoFixtureSite, site_id)
    if site is None:
        site = GeoFixtureSite(
            id=site_id,
            area_id=area_id,
            label="Private map pin",
            address_private=PIN_GUIDANCE,
            latitude=latitude,
            longitude=longitude,
            guidance=PIN_GUIDANCE,
            allow_handoff=False,
        )
        session.add(site)
        session.flush()
    return site


def location_assignment(area: GeoArea, site: GeoFixtureSite) -> LocationAssignment:
    if area.id == REAL_GEOGRAPHY_ID:
        return RealPinAssignment(
            source="real", latitude=site.latitude, longitude=site.longitude
        )
    if site.id.startswith(PIN_PREFIX):
        return PinAssignment(
            city_id=area.city_id,
            area_id=area.id,
            source="real" if site.id.startswith("pin-real-") else "demo",
            latitude=site.latitude,
            longitude=site.longitude,
        )
    return FixtureAssignment(city_id=area.city_id, area_id=area.id, site_id=site.id)


def assign_fixture(location: Location, site: GeoFixtureSite) -> None:
    location.geo_fixture_site_id = site.id
    location.address_private = site.address_private
    location.latitude = site.latitude
    location.longitude = site.longitude


def discard_unused_pin(session: Session, site_id: str | None) -> None:
    if site_id is None or not site_id.startswith(PIN_PREFIX):
        return
    session.flush()
    used = session.scalar(
        select(Location.id).where(Location.geo_fixture_site_id == site_id).limit(1)
    )
    if used is None and (site := session.get(GeoFixtureSite, site_id)) is not None:
        session.delete(site)


def matches_fixture(location: Location, site: GeoFixtureSite) -> bool:
    return (
        location.geo_fixture_site_id == site.id
        and location.address_private == site.address_private
        and location.latitude == site.latitude
        and location.longitude == site.longitude
    )


def canonical_location_matches():
    return and_(
        Location.address_private == GeoFixtureSite.address_private,
        Location.latitude == GeoFixtureSite.latitude,
        Location.longitude == GeoFixtureSite.longitude,
    )


def primary_place(session: Session, primary: OrganisationPrimaryLocation):
    return session.execute(
        select(GeoArea, GeoFixtureSite)
        .select_from(GeoArea)
        .join(GeoFixtureSite, GeoFixtureSite.area_id == GeoArea.id)
        .join(Location, Location.geo_fixture_site_id == GeoFixtureSite.id)
        .where(
            Location.id == primary.location_id,
            Location.organisation_id == primary.organisation_id,
            canonical_location_matches(),
        )
    ).one_or_none()


def primary_area(
    session: Session, primary: OrganisationPrimaryLocation
) -> GeoArea | None:
    place = primary_place(session, primary)
    return place[0] if place is not None else None


def real_marker(latitude: Decimal, longitude: Decimal) -> GeoPoint:
    def centre(value: Decimal, bound: int) -> float:
        cell = min(
            bound * 2 * REAL_CELL_SCALE - 1, floor((value + bound) * REAL_CELL_SCALE)
        )
        return (cell + 0.5) / REAL_CELL_SCALE - bound

    return GeoPoint(latitude=centre(latitude, 90), longitude=centre(longitude, 180))


def real_cell_id(point: GeoPoint) -> str:
    return f"real-{floor((point.latitude + 90) * REAL_CELL_SCALE)}-{floor((point.longitude + 180) * REAL_CELL_SCALE)}"


def primary_geography(area: GeoArea, site: GeoFixtureSite) -> PrimaryGeography:
    if site.id.startswith(REAL_PIN_PREFIX):
        marker = real_marker(site.latitude, site.longitude)
        return PrimaryGeography(
            city_id=REAL_GEOGRAPHY_ID,
            area_id=real_cell_id(marker),
            area_label=REAL_AREA_LABEL,
            marker=marker,
        )
    return PrimaryGeography(
        city_id=area.city_id, area_id=area.id, area_label=area.label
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
    place = (
        primary_place(session, primary)
        if include_submitted_area or primary.review_state == "APPROVED"
        else None
    )
    return VerificationSubmissionView(
        review_state=primary.review_state,
        verification_version=organisation.verification_version,
        primary=primary_geography(*place) if place is not None else None,
    )


def catalog(session: Session) -> GeographyCatalog:
    cities = session.scalars(
        select(GeoCity)
        .where(GeoCity.id != REAL_GEOGRAPHY_ID)
        .order_by(GeoCity.label, GeoCity.id)
    ).all()
    areas = session.scalars(
        select(GeoArea)
        .where(GeoArea.city_id != REAL_GEOGRAPHY_ID)
        .order_by(GeoArea.label, GeoArea.id)
    ).all()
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
        .where(
            GeoFixtureSite.area_id == area.id, ~GeoFixtureSite.id.startswith(PIN_PREFIX)
        )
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

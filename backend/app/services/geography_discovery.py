from uuid import UUID

from sqlalchemy import func, literal, select
from sqlalchemy.orm import Session

from app.core.database import Database
from app.models import (
    GeoArea,
    GeoCity,
    GeoFixtureSite,
    Location,
    Organisation,
    OrganisationMember,
    OrganisationPrimaryLocation,
)
from app.schemas.geography import (
    REAL_GEOGRAPHY_ID,
    DiscoveryGeography,
    GeographicPageFilters,
    GeographyFilters,
    GeoPoint,
    RecipientOrganisationCard,
    RecipientOrganisationPage,
)
from app.services.geography_places import (
    REAL_AREA_LABEL,
    REAL_CELL_SCALE,
    REAL_PIN_PREFIX,
    canonical_location_matches,
    invalid_geography,
    primary_area,
    primary_place,
    real_cell_id,
    real_marker,
)
from app.services.organisations import (
    DONOR_ACTIVE_STATUSES,
    active_actor,
    forbidden,
    not_found,
)

EARTH_RADIUS_KM = 6371.0088


def discovery_organisation(session: Session, actor_id: str, role: str) -> Organisation:
    actor = active_actor(session, actor_id)
    if actor.role != role:
        raise forbidden()
    organisation = session.scalar(
        select(Organisation)
        .join(OrganisationMember, OrganisationMember.organisation_id == Organisation.id)
        .where(
            OrganisationMember.user_id == actor.id,
            Organisation.type == role,
            Organisation.verification_status.in_(
                DONOR_ACTIVE_STATUSES if role == "DONOR" else ("VERIFIED",)
            ),
        )
    )
    if organisation is None:
        raise forbidden()
    return organisation


def discovery_origin(
    session: Session, organisation: Organisation, filters: GeographyFilters
) -> GeoArea | GeoCity | GeoPoint:
    if filters.city_id == REAL_GEOGRAPHY_ID:
        primary = session.get(OrganisationPrimaryLocation, organisation.id)
        if (
            primary
            and primary.review_state == "APPROVED"
            and primary.review_version == organisation.verification_version
        ):
            place = primary_place(session, primary)
            if place is not None and place[1].id.startswith(REAL_PIN_PREFIX):
                return real_marker(place[1].latitude, place[1].longitude)
        raise invalid_geography()
    city = session.get(GeoCity, filters.city_id)
    if city is None:
        raise invalid_geography()
    if filters.origin == "area":
        area = session.get(GeoArea, filters.origin_area_id)
        if area is None or area.city_id != city.id:
            raise invalid_geography()
        return area
    if filters.origin == "auto":
        primary = session.get(OrganisationPrimaryLocation, organisation.id)
        if primary is not None and primary.review_state == "APPROVED":
            area = primary_area(session, primary)
            if area is not None and area.city_id == city.id:
                return area
    return city


def distance_km(
    origin: GeoArea | GeoCity | GeoPoint,
    target_latitude=GeoArea.latitude,
    target_longitude=GeoArea.longitude,
):
    latitude = func.radians(origin.latitude)
    target = func.radians(target_latitude)
    d_lon = func.radians(target_longitude - origin.longitude)
    angular = func.pow(func.sin((target - latitude) / 2), 2) + (
        func.cos(latitude) * func.cos(target) * func.pow(func.sin(d_lon / 2), 2)
    )
    return func.round(
        2
        * EARTH_RADIUS_KM
        * func.asin(func.sqrt(func.least(1, func.greatest(0, angular)))),
        6,
    )


def real_geography(origin: GeoArea | GeoCity | GeoPoint, latitude, longitude):
    def centre(value, bound: int):
        cell = func.least(
            bound * 2 * REAL_CELL_SCALE - 1,
            func.floor((value + bound) * REAL_CELL_SCALE),
        )
        return (cell + literal(0.5)) / REAL_CELL_SCALE - bound

    lat, lon = centre(latitude, 90), centre(longitude, 180)
    distance = distance_km(origin, lat, lon)
    return distance, (
        literal(REAL_GEOGRAPHY_ID).label("city_id"),
        literal(REAL_AREA_LABEL).label("area_label"),
        lat.label("marker_latitude"),
        lon.label("marker_longitude"),
        distance.label("distance_km"),
    )


def geography_columns(distance):
    return (
        GeoArea.city_id,
        GeoArea.id.label("area_id"),
        GeoArea.label.label("area_label"),
        GeoArea.latitude.label("marker_latitude"),
        GeoArea.longitude.label("marker_longitude"),
        distance.label("distance_km"),
    )


def geography_view(row) -> DiscoveryGeography:
    band = next(
        (
            label
            for upper, label in (
                (5, "0–5 km"),
                (10, "5–10 km"),
                (25, "10–25 km"),
                (50, "25–50 km"),
            )
            if row["distance_km"] <= upper
        ),
        "Over 50 km",
    )
    marker = GeoPoint(
        latitude=row["marker_latitude"], longitude=row["marker_longitude"]
    )
    return DiscoveryGeography(
        city_id=row["city_id"],
        area_id=real_cell_id(marker)
        if row["city_id"] == REAL_GEOGRAPHY_ID
        else row["area_id"],
        area_label=row["area_label"],
        marker=marker,
        distance_band=band,
    )


def recipient_card(row) -> RecipientOrganisationCard:
    return RecipientOrganisationCard(
        id=row["id"], display_name=row["display_name"], geography=geography_view(row)
    )


class RecipientDiscovery:
    def __init__(self, database: Database, *, demo_mode: bool) -> None:
        self.database = database
        self.demo_mode = demo_mode

    def read(
        self,
        actor_id: str,
        filters: GeographicPageFilters,
        recipient_id: UUID | None = None,
    ) -> RecipientOrganisationPage:
        if not self.demo_mode:
            raise not_found()
        with self.database.sessions() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            donor = discovery_organisation(session, actor_id, "DONOR")
            origin = discovery_origin(session, donor, filters)
            if filters.city_id == REAL_GEOGRAPHY_ID:
                distance, geography = real_geography(
                    origin, Location.latitude, Location.longitude
                )
                eligible_area = (
                    (Location.id == OrganisationPrimaryLocation.location_id)
                    & GeoFixtureSite.id.startswith(REAL_PIN_PREFIX)
                    & canonical_location_matches()
                )
            else:
                distance = distance_km(origin)
                geography = geography_columns(distance)
                eligible_area = GeoArea.city_id == filters.city_id
            candidates = (
                select(
                    Organisation.id,
                    Organisation.name.label("display_name"),
                    *geography,
                    func.row_number()
                    .over(
                        partition_by=Organisation.id,
                        order_by=(distance, GeoArea.id, Location.id),
                    )
                    .label("place_rank"),
                )
                .join(
                    OrganisationPrimaryLocation,
                    OrganisationPrimaryLocation.organisation_id == Organisation.id,
                )
                .join(Location, Location.organisation_id == Organisation.id)
                .join(GeoFixtureSite, GeoFixtureSite.id == Location.geo_fixture_site_id)
                .join(GeoArea, GeoArea.id == GeoFixtureSite.area_id)
                .where(
                    Organisation.type == "RECIPIENT",
                    Organisation.verification_status == "VERIFIED",
                    OrganisationPrimaryLocation.review_state == "APPROVED",
                    OrganisationPrimaryLocation.review_version
                    == Organisation.verification_version,
                    Location.publish_coarse_area == 1,
                    eligible_area,
                )
            )
            if filters.mode == "nearby":
                candidates = candidates.where(distance <= (filters.radius_km or 10))
            if recipient_id is not None:
                candidates = candidates.where(Organisation.id == str(recipient_id))
            ranked = candidates.subquery()
            query = select(ranked).where(ranked.c.place_rank == 1)
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            order = (
                ranked.c.distance_km
                if filters.mode == "nearby"
                else ranked.c.display_name
            )
            results = session.execute(
                query.order_by(order, ranked.c.id)
                .limit(filters.limit)
                .offset(filters.offset)
            ).mappings()
            return RecipientOrganisationPage(
                items=[recipient_card(row) for row in results],
                total=total,
                limit=filters.limit,
                offset=filters.offset,
            )

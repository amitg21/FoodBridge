from uuid import UUID

from sqlalchemy import func, select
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
    DiscoveryGeography,
    GeographicPageFilters,
    GeographyFilters,
    GeoPoint,
    RecipientOrganisationCard,
    RecipientOrganisationPage,
)
from app.services.geography_places import invalid_geography, primary_area
from app.services.organisations import active_actor, forbidden, not_found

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
            Organisation.verification_status == "VERIFIED",
        )
    )
    if organisation is None:
        raise forbidden()
    return organisation


def discovery_origin(
    session: Session, organisation: Organisation, filters: GeographyFilters
) -> GeoArea | GeoCity:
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


def distance_km(origin: GeoArea | GeoCity):
    latitude = func.radians(origin.latitude)
    target = func.radians(GeoArea.latitude)
    d_lon = func.radians(GeoArea.longitude - origin.longitude)
    angular = func.pow(func.sin((target - latitude) / 2), 2) + (
        func.cos(latitude) * func.cos(target) * func.pow(func.sin(d_lon / 2), 2)
    )
    return func.round(
        2
        * EARTH_RADIUS_KM
        * func.asin(func.sqrt(func.least(1, func.greatest(0, angular)))),
        6,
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
    return DiscoveryGeography(
        city_id=row["city_id"],
        area_id=row["area_id"],
        area_label=row["area_label"],
        marker=GeoPoint(
            latitude=row["marker_latitude"], longitude=row["marker_longitude"]
        ),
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
            distance = distance_km(discovery_origin(session, donor, filters))
            candidates = (
                select(
                    Organisation.id,
                    Organisation.name.label("display_name"),
                    *geography_columns(distance),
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
                    GeoArea.city_id == filters.city_id,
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

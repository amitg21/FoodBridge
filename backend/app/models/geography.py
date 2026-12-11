from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    PrimaryKeyConstraint,
    String,
)
from sqlalchemy.dialects.mysql import DATETIME, DECIMAL, INTEGER, TINYINT
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.identity import EXACT_COLLATION, TABLE_OPTIONS

GEO_ID = String(40, collation=EXACT_COLLATION)


class GeoCity(Base):
    __tablename__ = "geo_cities"
    __table_args__ = (PrimaryKeyConstraint("id", name="pk_geo_cities"), TABLE_OPTIONS)

    id: Mapped[str] = mapped_column(GEO_ID)
    label: Mapped[str] = mapped_column(String(120))
    region: Mapped[str] = mapped_column(String(120))
    latitude: Mapped[Decimal] = mapped_column(DECIMAL(9, 6))
    longitude: Mapped[Decimal] = mapped_column(DECIMAL(9, 6))


class GeoArea(Base):
    __tablename__ = "geo_areas"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_geo_areas"),
        Index("ix_geo_areas_city", "city_id", "id"),
        TABLE_OPTIONS,
    )

    id: Mapped[str] = mapped_column(GEO_ID)
    city_id: Mapped[str] = mapped_column(
        GEO_ID,
        ForeignKey("geo_cities.id", name="fk_geo_areas_city", ondelete="RESTRICT"),
    )
    label: Mapped[str] = mapped_column(String(120))
    latitude: Mapped[Decimal] = mapped_column(DECIMAL(9, 6))
    longitude: Mapped[Decimal] = mapped_column(DECIMAL(9, 6))


class GeoFixtureSite(Base):
    __tablename__ = "geo_fixture_sites"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_geo_fixture_sites"),
        Index("ix_geo_fixture_sites_area", "area_id", "id"),
        CheckConstraint("allow_handoff IN (0, 1)", name="ck_geo_sites_handoff"),
        TABLE_OPTIONS,
    )

    id: Mapped[str] = mapped_column(GEO_ID)
    area_id: Mapped[str] = mapped_column(
        GEO_ID,
        ForeignKey("geo_areas.id", name="fk_geo_sites_area", ondelete="RESTRICT"),
    )
    label: Mapped[str] = mapped_column(String(120))
    address_private: Mapped[str] = mapped_column(String(255))
    latitude: Mapped[Decimal] = mapped_column(DECIMAL(9, 6))
    longitude: Mapped[Decimal] = mapped_column(DECIMAL(9, 6))
    guidance: Mapped[str] = mapped_column(String(255))
    allow_handoff: Mapped[bool] = mapped_column(TINYINT(1))


class OrganisationPrimaryLocation(Base):
    __tablename__ = "organisation_primary_locations"
    __table_args__ = (
        PrimaryKeyConstraint(
            "organisation_id", name="pk_organisation_primary_locations"
        ),
        ForeignKeyConstraint(
            ["organisation_id", "location_id"],
            ["locations.organisation_id", "locations.id"],
            name="fk_primary_location_owned",
            ondelete="RESTRICT",
        ),
        Index("ix_primary_location_owned", "organisation_id", "location_id"),
        CheckConstraint(
            "review_state IN ('SUBMITTED', 'APPROVED', 'REJECTED')",
            name="ck_primary_location_review_state",
        ),
        TABLE_OPTIONS,
    )

    organisation_id: Mapped[str] = mapped_column(CHAR(36))
    location_id: Mapped[str] = mapped_column(CHAR(36))
    submitted_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    review_state: Mapped[str] = mapped_column(String(9, collation=EXACT_COLLATION))
    review_version: Mapped[int] = mapped_column(INTEGER(unsigned=True))


class PickupGeoSnapshot(Base):
    __tablename__ = "pickup_geo_snapshots"
    __table_args__ = (
        PrimaryKeyConstraint("donation_id", name="pk_pickup_geo_snapshots"),
        Index("ix_pickup_geo_area", "area_id", "donation_id"),
        CheckConstraint("allow_handoff IN (0, 1)", name="ck_pickup_geo_handoff"),
        TABLE_OPTIONS,
    )

    donation_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("donations.id", name="fk_pickup_geo_donation", ondelete="RESTRICT"),
    )
    area_id: Mapped[str] = mapped_column(
        GEO_ID,
        ForeignKey("geo_areas.id", name="fk_pickup_geo_area", ondelete="RESTRICT"),
    )
    latitude: Mapped[Decimal] = mapped_column(DECIMAL(9, 6))
    longitude: Mapped[Decimal] = mapped_column(DECIMAL(9, 6))
    guidance: Mapped[str] = mapped_column(String(255))
    allow_handoff: Mapped[bool] = mapped_column(TINYINT(1))

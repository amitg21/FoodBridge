from datetime import datetime
from decimal import Decimal
from json import dumps
from typing import get_args

from sqlalchemy import (
    CHAR,
    JSON,
    CheckConstraint,
    Computed,
    ForeignKey,
    Index,
    LargeBinary,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mysql import DATETIME, DECIMAL, INTEGER, MEDIUMBLOB, TINYINT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.identity import (
    EXACT_COLLATION,
    TABLE_OPTIONS,
    Location,
    Organisation,
    UpdatedRecord,
)
from app.schemas.supply_demand import (
    AllergenCode,
    FoodCategory,
    Lifecycle,
    StorageCode,
    Urgency,
)

OPEN_DEFAULT = text("'OPEN'")
ZERO_DEFAULT = text("0")
OPEN_SLOT = "CASE WHEN lifecycle = 'OPEN' THEN 1 ELSE NULL END"

DONATION_CONTENT_CHECK = (
    "(food_items IS NULL AND food_name IS NOT NULL AND category IS NOT NULL "
    "AND total_servings IS NOT NULL) OR (food_items IS NOT NULL "
    "AND listing_kind = 'SYNTHETIC' AND food_name IS NULL AND category IS NULL "
    "AND total_servings IS NULL AND reserved_servings = 0 AND completed_servings = 0 "
    "AND JSON_TYPE(food_items) = 'ARRAY' AND JSON_LENGTH(food_items) BETWEEN 1 AND 10)"
)


def code_check(table: str, column: str, codes: tuple[str, ...]) -> CheckConstraint:
    literals = ", ".join(f"'{code}'" for code in codes)
    return CheckConstraint(f"{column} IN ({literals})", name=f"ck_{table}_{column}")


def code_array_check(
    table: str, column: str, codes: tuple[str, ...], *, minimum: int = 0
) -> CheckConstraint:
    schema = dumps(
        {
            "type": "array",
            "items": {"type": "string", "enum": codes},
            "minItems": minimum,
            "maxItems": len(codes),
            "uniqueItems": True,
        }
    )
    return CheckConstraint(
        f"JSON_SCHEMA_VALID('{schema}', {column})", name=f"ck_{table}_{column}"
    )


class Donation(UpdatedRecord, Base):
    __tablename__ = "donations"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_donations"),
        Index("ix_donations_donor_org_id", "donor_org_id"),
        Index("ix_donations_location_id", "location_id"),
        Index("ix_donations_lifecycle_deadline", "lifecycle", "collection_deadline"),
        CheckConstraint("total_servings > 0", name="ck_donations_total_servings"),
        CheckConstraint(
            "reserved_servings >= 0 AND completed_servings >= 0 "
            "AND reserved_servings + completed_servings <= total_servings",
            name="ck_donations_serving_counters",
        ),
        CheckConstraint(
            "preparation_at < collection_deadline", name="ck_donations_time_window"
        ),
        code_check("donations", "lifecycle", get_args(Lifecycle)),
        code_check("donations", "category", get_args(FoodCategory)),
        CheckConstraint(
            "listing_kind IN ('DECLARED', 'SYNTHETIC') "
            "AND (listing_kind <> 'SYNTHETIC' OR preparation_at IS NULL)",
            name="ck_donations_listing_kind",
        ),
        CheckConstraint(
            "pickup_snapshot IS NULL OR "
            "(listing_kind = 'SYNTHETIC' AND JSON_TYPE(pickup_snapshot) = 'OBJECT')",
            name="ck_donations_pickup_snapshot",
        ),
        CheckConstraint(
            "CHAR_LENGTH(TRIM(food_name)) > 0", name="ck_donations_food_name"
        ),
        CheckConstraint(DONATION_CONTENT_CHECK, name="ck_donations_content_mode"),
        TABLE_OPTIONS,
    )

    donor_org_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey(
            "organisations.id", name="fk_donations_donor_org", ondelete="RESTRICT"
        ),
    )
    location_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("locations.id", name="fk_donations_location", ondelete="RESTRICT"),
    )
    food_name: Mapped[str | None] = mapped_column(String(160))
    food_items: Mapped[list[dict[str, str | None]] | None] = mapped_column(
        JSON(none_as_null=True)
    )
    photo_jpeg: Mapped[bytes | None] = mapped_column(
        MEDIUMBLOB().with_variant(LargeBinary(), "sqlite"), deferred=True
    )
    listing_kind: Mapped[str] = mapped_column(
        String(9, collation=EXACT_COLLATION), server_default=text("'DECLARED'")
    )
    pickup_snapshot: Mapped[dict[str, str] | None] = mapped_column(
        JSON(none_as_null=True), deferred=True
    )
    category: Mapped[str | None] = mapped_column(String(24, collation=EXACT_COLLATION))
    total_servings: Mapped[int | None] = mapped_column(INTEGER())
    reserved_servings: Mapped[int] = mapped_column(
        INTEGER(), server_default=ZERO_DEFAULT
    )
    completed_servings: Mapped[int] = mapped_column(
        INTEGER(), server_default=ZERO_DEFAULT
    )
    preparation_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    collection_deadline: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    lifecycle: Mapped[str] = mapped_column(
        String(9, collation=EXACT_COLLATION), server_default=OPEN_DEFAULT
    )

    donor: Mapped[Organisation] = relationship()
    location: Mapped[Location] = relationship()
    safety_record: Mapped[FoodSafetyRecord | None] = relationship(
        back_populates="donation", passive_deletes="all"
    )


class FoodSafetyRecord(UpdatedRecord, Base):
    __tablename__ = "food_safety_records"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_food_safety_records"),
        UniqueConstraint("donation_id", name="uq_food_safety_records_donation_id"),
        code_check("food_safety_records", "storage_requirement", get_args(StorageCode)),
        CheckConstraint(
            "CHAR_LENGTH(TRIM(handling_declaration)) > 0",
            name="ck_food_safety_records_handling_declaration",
        ),
        CheckConstraint(
            "allergens_known IN (0, 1)", name="ck_food_safety_records_allergens_known"
        ),
        code_array_check(
            "food_safety_records", "allergen_codes", get_args(AllergenCode)
        ),
        CheckConstraint(
            "allergens_known = 1 OR JSON_LENGTH(allergen_codes) = 0",
            name="ck_food_safety_records_unknown_allergens",
        ),
        TABLE_OPTIONS,
    )

    donation_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey(
            "donations.id", name="fk_food_safety_records_donation", ondelete="RESTRICT"
        ),
    )
    storage_requirement: Mapped[str] = mapped_column(
        String(16, collation=EXACT_COLLATION)
    )
    handling_declaration: Mapped[str] = mapped_column(String(500))
    allergen_codes: Mapped[list[str]] = mapped_column(JSON(none_as_null=True))
    allergens_known: Mapped[bool] = mapped_column(TINYINT(1))
    donor_attested_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))

    donation: Mapped[Donation] = relationship(back_populates="safety_record")


class FoodRequest(UpdatedRecord, Base):
    __tablename__ = "food_requests"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_food_requests"),
        UniqueConstraint(
            "recipient_org_id",
            "location_id",
            "open_slot",
            name="uq_food_requests_open_slot",
        ),
        Index("ix_food_requests_recipient_org_id", "recipient_org_id"),
        Index("ix_food_requests_location_id", "location_id"),
        Index(
            "ix_food_requests_lifecycle_availability_end",
            "lifecycle",
            "availability_end",
        ),
        CheckConstraint(
            "requested_servings > 0 AND capacity_servings > 0 AND capacity_servings <= requested_servings",
            name="ck_food_requests_serving_capacity",
        ),
        CheckConstraint(
            "reserved_servings >= 0 AND completed_servings >= 0 "
            "AND reserved_servings + completed_servings <= capacity_servings",
            name="ck_food_requests_serving_counters",
        ),
        CheckConstraint(
            "availability_start < availability_end", name="ck_food_requests_time_window"
        ),
        CheckConstraint("max_distance_km > 0", name="ck_food_requests_max_distance"),
        code_check("food_requests", "lifecycle", get_args(Lifecycle)),
        code_check("food_requests", "urgency", get_args(Urgency)),
        code_array_check(
            "food_requests", "accepted_categories", get_args(FoodCategory), minimum=1
        ),
        code_array_check(
            "food_requests", "supported_storage", get_args(StorageCode), minimum=1
        ),
        code_array_check("food_requests", "excluded_allergens", get_args(AllergenCode)),
        TABLE_OPTIONS,
    )

    recipient_org_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey(
            "organisations.id",
            name="fk_food_requests_recipient_org",
            ondelete="RESTRICT",
        ),
    )
    location_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey(
            "locations.id", name="fk_food_requests_location", ondelete="RESTRICT"
        ),
    )
    requested_servings: Mapped[int] = mapped_column(INTEGER())
    capacity_servings: Mapped[int] = mapped_column(INTEGER())
    reserved_servings: Mapped[int] = mapped_column(
        INTEGER(), server_default=ZERO_DEFAULT
    )
    completed_servings: Mapped[int] = mapped_column(
        INTEGER(), server_default=ZERO_DEFAULT
    )
    urgency: Mapped[str] = mapped_column(String(6, collation=EXACT_COLLATION))
    accepted_categories: Mapped[list[str]] = mapped_column(JSON(none_as_null=True))
    supported_storage: Mapped[list[str]] = mapped_column(JSON(none_as_null=True))
    excluded_allergens: Mapped[list[str]] = mapped_column(JSON(none_as_null=True))
    availability_start: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    availability_end: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    max_distance_km: Mapped[Decimal] = mapped_column(DECIMAL(8, 3))
    lifecycle: Mapped[str] = mapped_column(
        String(9, collation=EXACT_COLLATION), server_default=OPEN_DEFAULT
    )
    open_slot: Mapped[int | None] = mapped_column(
        TINYINT(), Computed(OPEN_SLOT, persisted=False)
    )

    recipient: Mapped[Organisation] = relationship()
    location: Mapped[Location] = relationship()

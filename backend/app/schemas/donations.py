from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BeforeValidator, Field, StrictBool, model_validator

from app.schemas.geography import DiscoveryGeography, GeographicPageFilters
from app.schemas.supply_demand import (
    AllergenCode,
    Allergens,
    FoodCategory,
    FoodName,
    HandlingDeclaration,
    Lifecycle,
    Servings,
    StorageCode,
    SupplyDemandContract,
    Timestamp,
)
from app.services.donation_photos import MAX_PHOTO_BASE64


class DeclarationPatch(SupplyDemandContract):
    attested: StrictBool
    storage_requirement: StorageCode | None = None
    handling_declaration: HandlingDeclaration | None = None
    allergen_codes: Allergens | None = None
    allergens_known: StrictBool | None = None

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if not self.attested or any(
            getattr(self, field) is None for field in self.model_fields_set
        ):
            raise ValueError("Provide an explicit attestation and non-null values")
        return self


class FoodItem(SupplyDemandContract):
    name: FoodName
    category: FoodCategory | None = None


FoodItems = Annotated[list[FoodItem], Field(min_length=1, max_length=10)]


class DonationPatch(SupplyDemandContract):
    location_id: UUID | None = None
    items: FoodItems | None = None
    food_name: FoodName | None = None
    category: FoodCategory | None = None
    total_servings: Servings | None = None
    preparation_at: Timestamp | None = None
    collection_deadline: Timestamp | None = None
    safety: DeclarationPatch | None = None
    photo_base64: str | None = Field(
        default=None, min_length=4, max_length=MAX_PHOTO_BASE64, repr=False
    )

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, field) is None
            for field in self.model_fields_set - {"preparation_at", "photo_base64"}
        ):
            raise ValueError(
                "Provide at least one editable field with a non-null value"
            )
        if (
            self.model_fields_set == {"safety"}
            and self.safety is not None
            and self.safety.model_fields_set == {"attested"}
        ):
            raise ValueError("Attestation requires an applicable edit")
        return self


def integer_query(value: object) -> int:
    if type(value) is int:
        return value
    if (
        isinstance(value, str)
        and value.isascii()
        and value.isdecimal()
        and len(value) <= 5
    ):
        return int(value)
    raise ValueError("Provide a decimal integer")


QueryInteger = Annotated[int, BeforeValidator(integer_query)]
ShowcaseStatus = Literal[
    "AVAILABLE", "RESERVED", "COMPLETED", "CANCELLED", "EXPIRED", "ARCHIVED"
]


class DonationFilters(SupplyDemandContract):
    limit: QueryInteger = Field(default=20, ge=1, le=100)
    offset: QueryInteger = Field(default=0, ge=0, le=10_000)
    lifecycle: Lifecycle | None = None
    category: FoodCategory | None = None
    view: Literal["active", "history"] | None = None
    status: ShowcaseStatus | None = None


class SyntheticDonationCreate(SupplyDemandContract):
    location_id: UUID
    items: FoodItems
    collection_deadline: Timestamp
    photo_base64: str | None = Field(
        default=None, min_length=4, max_length=MAX_PHOTO_BASE64, repr=False
    )


class DiscoveryFilters(GeographicPageFilters):
    limit: QueryInteger = Field(default=20, ge=1, le=100)
    offset: QueryInteger = Field(default=0, ge=0, le=10_000)
    category: FoodCategory | None = None


class DiscoveryListing(SupplyDemandContract):
    id: UUID
    items: FoodItems
    donor_display_name: str
    collection_deadline: AwareDatetime
    geography: DiscoveryGeography
    photo_base64: str | None = Field(
        default=None, exclude_if=lambda value: value is None, repr=False
    )
    has_active_reservation: bool = Field(
        default=False, exclude_if=lambda value: not value
    )


class DiscoveryPage(SupplyDemandContract):
    items: list[DiscoveryListing]
    limit: int
    offset: int
    total: int


class CancelDonation(SupplyDemandContract):
    """Cancellation takes a required empty JSON object."""


class DeclarationSummary(SupplyDemandContract):
    storage_requirement: StorageCode
    allergen_codes: list[AllergenCode]
    allergens_known: bool
    donor_attested_at: AwareDatetime


class DeclarationDetail(DeclarationSummary):
    handling_declaration: str | None


class DonationRecord(SupplyDemandContract):
    id: UUID
    donor_org_id: UUID
    location_id: UUID
    lifecycle: Lifecycle
    collection_deadline: AwareDatetime
    deadline_elapsed: bool
    created_at: AwareDatetime
    updated_at: AwareDatetime


class DonationSummary(DonationRecord):
    food_name: str
    category: FoodCategory
    total_servings: int
    reserved_servings: int
    completed_servings: int
    available_servings: int
    preparation_at: AwareDatetime | None
    listing_kind: Literal["DECLARED"]
    safety: DeclarationSummary | None


class DonationDetail(DonationSummary):
    safety: DeclarationDetail | None


class ShowcaseDonation(DonationRecord):
    listing_kind: Literal["SYNTHETIC"] = "SYNTHETIC"
    items: FoodItems
    photo_base64: str | None = Field(
        default=None, exclude_if=lambda value: value is None, repr=False
    )
    status: Literal[
        "AVAILABLE", "RESERVED", "COMPLETED", "CANCELLED", "EXPIRED", "ARCHIVED"
    ]
    legacy_listing: bool
    has_reservation_history: bool = Field(
        default=False, exclude_if=lambda value: not value
    )


class DonationPage(SupplyDemandContract):
    items: list[DonationSummary | ShowcaseDonation]
    limit: int
    offset: int
    total: int


class DonationCreated(SupplyDemandContract):
    id: UUID
    lifecycle: Literal["OPEN"] = "OPEN"
    created_at: AwareDatetime


class DonationCancelled(SupplyDemandContract):
    id: UUID
    lifecycle: Literal["CANCELLED"] = "CANCELLED"
    cancelled_at: AwareDatetime

"""Supply and demand input and audit contracts for the local prototype."""

import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from json import loads
from typing import Annotated, Literal, Self, get_args
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    TypeAdapter,
    field_validator,
    model_validator,
)

from app.schemas.organisations import safe_text

FoodCategory = Literal[
    "COOKED_VEG", "COOKED_NON_VEG", "BAKED_GOODS", "FRESH_PRODUCE", "PACKAGED_FOOD"
]
StorageCode = Literal["AMBIENT", "HOT_CONTROLLED", "CHILLED", "FROZEN"]
AllergenCode = Literal[
    "CELERY",
    "CRUSTACEANS",
    "EGG",
    "FISH",
    "GLUTEN_CEREALS",
    "LUPIN",
    "MILK",
    "MOLLUSCS",
    "MUSTARD",
    "PEANUT",
    "SESAME",
    "SOY",
    "SULPHITES",
    "TREE_NUTS",
]
Lifecycle = Literal["OPEN", "CLOSED", "EXPIRED", "CANCELLED"]
Urgency = Literal["LOW", "MEDIUM", "HIGH"]

MAX_SERVINGS = 2**31 - 1
MAX_STORED_DISTANCE_KM = Decimal("99999.999")
UTC_INPUT = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def require_timestamp(value: object) -> object:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and UTC_INPUT.fullmatch(value):
        return value
    raise ValueError(
        "Use an ISO-8601 timestamp with an offset and up to six fractional digits"
    )


def normalize_utc(value: datetime) -> datetime:
    try:
        utc = value.astimezone(UTC)
    except OverflowError, ValueError:
        raise ValueError("Timestamp is outside the supported UTC range") from None
    if utc.year < 1000:
        raise ValueError("Timestamp is outside the supported UTC range")
    return utc


def validate_distance(value: object) -> Decimal:
    if type(value) not in {int, float, Decimal}:
        raise ValueError("Distance must be a number")
    distance = Decimal(str(value))
    if (
        not distance.is_finite()
        or not 0 < distance <= MAX_STORED_DISTANCE_KM
        or distance.as_tuple().exponent < -3
    ):
        raise ValueError("Distance must fit the positive three-decimal storage range")
    return distance


def distinct_codes[Code: str](values: list[Code]) -> list[Code]:
    if len(values) != len(set(values)):
        raise ValueError("Duplicate entries are not allowed")
    return values


def reject_text_controls(value: object) -> object:
    return safe_text(value) if isinstance(value, str) else value


Servings = Annotated[int, Field(strict=True, ge=1, le=MAX_SERVINGS)]
Timestamp = Annotated[
    AwareDatetime, BeforeValidator(require_timestamp), AfterValidator(normalize_utc)
]
Distance = Annotated[Decimal, BeforeValidator(validate_distance)]
FoodName = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=160),
    BeforeValidator(reject_text_controls),
]
HandlingDeclaration = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=500),
    BeforeValidator(reject_text_controls),
]
Categories = Annotated[
    list[FoodCategory],
    Field(strict=True, min_length=1, max_length=len(get_args(FoodCategory))),
    AfterValidator(distinct_codes),
]
StorageCapabilities = Annotated[
    list[StorageCode],
    Field(strict=True, min_length=1, max_length=len(get_args(StorageCode))),
    AfterValidator(distinct_codes),
]
Allergens = Annotated[
    list[AllergenCode],
    Field(strict=True, max_length=len(get_args(AllergenCode))),
    AfterValidator(distinct_codes),
]


class SupplyDemandContract(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class FoodSafetyDeclaration(SupplyDemandContract):
    """Donor-reported information used for compatibility checks."""

    storage_requirement: StorageCode
    handling_declaration: HandlingDeclaration
    allergen_codes: Allergens
    allergens_known: StrictBool
    attested: StrictBool

    @model_validator(mode="after")
    def check_declaration(self) -> Self:
        if not self.attested:
            raise ValueError("Explicit donor attestation is required")
        if not self.allergens_known and self.allergen_codes:
            raise ValueError("Unknown allergens require an empty list")
        return self


class DonationCreate(SupplyDemandContract):
    location_id: UUID
    food_name: FoodName
    category: FoodCategory
    total_servings: Servings
    preparation_at: Timestamp
    collection_deadline: Timestamp
    safety: FoodSafetyDeclaration

    @model_validator(mode="after")
    def check_window(self) -> Self:
        if self.preparation_at >= self.collection_deadline:
            raise ValueError("Collection deadline must follow preparation")
        return self


class FoodRequestCreate(SupplyDemandContract):
    location_id: UUID
    requested_servings: Servings
    capacity_servings: Servings
    urgency: Urgency
    accepted_categories: Categories
    supported_storage: StorageCapabilities
    excluded_allergens: Allergens
    availability_start: Timestamp
    availability_end: Timestamp
    max_distance_km: Distance

    @classmethod
    def from_json_body(cls, body: str | bytes) -> Self:
        """Validate a bounded request body without rounding JSON number tokens."""
        try:
            payload = loads(body, parse_float=Decimal)
        except InvalidOperation:
            raise ValueError("JSON number is outside the supported range") from None
        return cls.model_validate(payload)

    @model_validator(mode="after")
    def check_capacity_and_window(self) -> Self:
        if self.capacity_servings > self.requested_servings:
            raise ValueError("Capacity cannot exceed requested servings")
        if self.availability_start >= self.availability_end:
            raise ValueError("Availability end must follow availability start")
        return self


DonationEditField = Literal[
    "location_id",
    "food_name",
    "category",
    "total_servings",
    "preparation_at",
    "collection_deadline",
    "storage_requirement",
    "handling_declaration",
    "allergen_codes",
    "allergens_known",
    "attested",
]
FoodRequestEditField = Literal[
    "location_id",
    "requested_servings",
    "capacity_servings",
    "urgency",
    "accepted_categories",
    "supported_storage",
    "excluded_allergens",
    "availability_start",
    "availability_end",
    "max_distance_km",
]


class AuditMetadata(SupplyDemandContract):
    organisation_id: UUID


class CreationMetadata(AuditMetadata):
    to_lifecycle: Literal["OPEN"] = "OPEN"


class DonationEditMetadata(AuditMetadata):
    changed_fields: Annotated[
        list[DonationEditField],
        Field(strict=True, min_length=1, max_length=len(get_args(DonationEditField))),
    ]

    @field_validator("changed_fields")
    @classmethod
    def sort_fields(cls, values: list[DonationEditField]) -> list[DonationEditField]:
        return sorted(distinct_codes(values))


class FoodRequestEditMetadata(AuditMetadata):
    changed_fields: Annotated[
        list[FoodRequestEditField],
        Field(
            strict=True, min_length=1, max_length=len(get_args(FoodRequestEditField))
        ),
    ]

    @field_validator("changed_fields")
    @classmethod
    def sort_fields(
        cls, values: list[FoodRequestEditField]
    ) -> list[FoodRequestEditField]:
        return sorted(distinct_codes(values))


class CancellationMetadata(AuditMetadata):
    from_lifecycle: Literal["OPEN"]
    to_lifecycle: Literal["CANCELLED"] = "CANCELLED"
    reason_code: Literal["OWNER_CANCELLED"] = "OWNER_CANCELLED"


class ExpiryMetadata(AuditMetadata):
    from_lifecycle: Literal["OPEN"]
    to_lifecycle: Literal["EXPIRED"] = "EXPIRED"


class DonationExpiryMetadata(ExpiryMetadata):
    reason_code: Literal["COLLECTION_DEADLINE_ELAPSED"] = "COLLECTION_DEADLINE_ELAPSED"


class FoodRequestExpiryMetadata(ExpiryMetadata):
    reason_code: Literal["AVAILABILITY_ENDED"] = "AVAILABILITY_ENDED"


class AuditEvent(SupplyDemandContract):
    entity_id: UUID
    actor_user_id: UUID

    def log_fields(self) -> dict[str, object]:
        fields = self.model_dump(mode="json")
        fields["entity_type"] = (
            "donation" if fields["action"].startswith("DONATION_") else "food_request"
        )
        return fields


class CreatedEvent(AuditEvent):
    action: Literal["DONATION_CREATED", "FOOD_REQUEST_CREATED"]
    sanitized_metadata: CreationMetadata


class DonationEditedEvent(AuditEvent):
    action: Literal["DONATION_UPDATED"]
    sanitized_metadata: DonationEditMetadata


class FoodRequestEditedEvent(AuditEvent):
    action: Literal["FOOD_REQUEST_UPDATED"]
    sanitized_metadata: FoodRequestEditMetadata


class CancelledEvent(AuditEvent):
    action: Literal["DONATION_CANCELLED", "FOOD_REQUEST_CANCELLED"]
    sanitized_metadata: CancellationMetadata


class DonationExpiredEvent(AuditEvent):
    action: Literal["DONATION_EXPIRED"]
    actor_user_id: None = None
    sanitized_metadata: DonationExpiryMetadata


class FoodRequestExpiredEvent(AuditEvent):
    action: Literal["FOOD_REQUEST_EXPIRED"]
    actor_user_id: None = None
    sanitized_metadata: FoodRequestExpiryMetadata


SUPPLY_DEMAND_AUDIT = TypeAdapter(
    Annotated[
        CreatedEvent
        | DonationEditedEvent
        | FoodRequestEditedEvent
        | CancelledEvent
        | DonationExpiredEvent
        | FoodRequestExpiredEvent,
        Field(discriminator="action"),
    ]
)

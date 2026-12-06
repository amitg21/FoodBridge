from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    Field,
    PlainSerializer,
    WithJsonSchema,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from app.schemas.donations import QueryInteger
from app.schemas.supply_demand import (
    DISTANCE_JSON_SCHEMA,
    Allergens,
    Categories,
    Distance,
    Lifecycle,
    Servings,
    StorageCapabilities,
    SupplyDemandContract,
    Timestamp,
    Urgency,
    load_request_object,
)


def describe_patch(schema: dict) -> None:
    schema["minProperties"] = 1
    for field in schema["properties"].values():
        field.pop("default", None)


class FoodRequestPatch(SupplyDemandContract):
    model_config = {"json_schema_extra": describe_patch}

    location_id: UUID | SkipJsonSchema[None] = None
    requested_servings: Servings | SkipJsonSchema[None] = None
    capacity_servings: Servings | SkipJsonSchema[None] = None
    urgency: Urgency | SkipJsonSchema[None] = None
    accepted_categories: Categories | SkipJsonSchema[None] = None
    supported_storage: StorageCapabilities | SkipJsonSchema[None] = None
    excluded_allergens: Allergens | SkipJsonSchema[None] = None
    availability_start: Timestamp | SkipJsonSchema[None] = None
    availability_end: Timestamp | SkipJsonSchema[None] = None
    max_distance_km: Distance | SkipJsonSchema[None] = None

    @classmethod
    def from_json_body(cls, body: str | bytes) -> Self:
        return cls.model_validate(load_request_object(body))

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, field) is None for field in self.model_fields_set
        ):
            raise ValueError(
                "Provide at least one editable field with a non-null value"
            )
        return self


class FoodRequestFilters(SupplyDemandContract):
    limit: QueryInteger = Field(default=20, ge=1, le=100)
    offset: QueryInteger = Field(default=0, ge=0, le=10_000)
    lifecycle: Lifecycle | None = None
    urgency: Urgency | None = None


class CancelFoodRequest(SupplyDemandContract):
    """Cancellation takes a required empty JSON object."""


def distance_json_number(distance: Decimal) -> float:
    # DECIMAL(8,3) has at most eight significant digits. The shortest JSON
    # representation of its float has the same decimal value at this scale.
    return float(distance)


NumericDistance = Annotated[
    Distance,
    PlainSerializer(distance_json_number, return_type=float, when_used="json"),
    WithJsonSchema(DISTANCE_JSON_SCHEMA, mode="serialization"),
]


class FoodRequestDetail(SupplyDemandContract):
    id: UUID
    recipient_org_id: UUID
    location_id: UUID
    requested_servings: Servings
    capacity_servings: Servings
    reserved_servings: int
    completed_servings: int
    remaining_capacity_servings: int
    urgency: Urgency
    accepted_categories: Categories
    supported_storage: StorageCapabilities
    excluded_allergens: Allergens
    availability_start: AwareDatetime
    availability_end: AwareDatetime
    max_distance_km: NumericDistance
    availability_not_started: bool
    availability_elapsed: bool
    lifecycle: Lifecycle
    created_at: AwareDatetime
    updated_at: AwareDatetime


class FoodRequestPage(SupplyDemandContract):
    items: list[FoodRequestDetail]
    limit: int
    offset: int
    total: int


class FoodRequestCreated(SupplyDemandContract):
    id: UUID
    lifecycle: Literal["OPEN"] = "OPEN"
    created_at: AwareDatetime


class FoodRequestCancelled(SupplyDemandContract):
    id: UUID
    lifecycle: Literal["CANCELLED"] = "CANCELLED"
    cancelled_at: AwareDatetime

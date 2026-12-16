from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from app.schemas.donations import FoodItems, QueryInteger
from app.schemas.organisations import Address, LocationLabel, PickupPhone
from app.schemas.supply_demand import SupplyDemandContract

ReservationStatus = Literal["ACTIVE", "CANCELLED", "EXPIRED", "COMPLETED"]


class ReserveFood(SupplyDemandContract):
    donation_id: UUID
    radius_km: Literal[5, 10, 25, 50] = 50


class ReservationFilters(SupplyDemandContract):
    limit: QueryInteger = Field(default=20, ge=1, le=100)
    offset: QueryInteger = Field(default=0, ge=0, le=10_000)
    view: Literal["active", "history"] = "active"


class PickupPlace(SupplyDemandContract):
    label: LocationLabel
    address: Address


class ReservationSummary(SupplyDemandContract):
    id: UUID
    donation_id: UUID
    items: FoodItems
    organisation_name: str
    legacy_pickup: bool
    status: ReservationStatus
    expires_at: AwareDatetime
    created_at: AwareDatetime
    ended_at: AwareDatetime | None


class PartnerReservationDetail(ReservationSummary):
    pickup_phone: PickupPhone | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class ReservationDetail(PartnerReservationDetail):
    pickup: PickupPlace | None


class ReservationPage(SupplyDemandContract):
    items: list[ReservationSummary]
    limit: int
    offset: int
    total: int


class ReservationCreated(SupplyDemandContract):
    id: UUID
    lifecycle: Literal["ACTIVE"] = "ACTIVE"
    created_at: AwareDatetime


class ReservationCancelled(SupplyDemandContract):
    id: UUID
    lifecycle: Literal["CANCELLED"] = "CANCELLED"
    cancelled_at: AwareDatetime

from typing import Literal

from pydantic import AwareDatetime, Field, NonNegativeInt

from app.schemas.reservations import ReservationSummary
from app.schemas.supply_demand import SupplyDemandContract


class PickupActivity(SupplyDemandContract):
    active_pickups: NonNegativeInt


class DonorActivity(PickupActivity):
    active_listings: NonNegativeInt


class HomeTotals(SupplyDemandContract):
    confirmed_pickups: NonNegativeInt
    server_time: AwareDatetime
    active_pickup: ReservationSummary | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    recent_handovers: list[ReservationSummary] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )


class DonorHome(HomeTotals):
    role: Literal["DONOR"] = "DONOR"
    activity: DonorActivity


class RecipientHome(HomeTotals):
    role: Literal["RECIPIENT"] = "RECIPIENT"
    activity: PickupActivity

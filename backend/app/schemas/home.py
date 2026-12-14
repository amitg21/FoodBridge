from typing import Literal

from pydantic import AwareDatetime, NonNegativeInt

from app.schemas.supply_demand import SupplyDemandContract


class PickupActivity(SupplyDemandContract):
    active_pickups: NonNegativeInt


class DonorActivity(PickupActivity):
    active_listings: NonNegativeInt


class HomeTotals(SupplyDemandContract):
    confirmed_pickups: NonNegativeInt
    server_time: AwareDatetime


class DonorHome(HomeTotals):
    role: Literal["DONOR"] = "DONOR"
    activity: DonorActivity


class RecipientHome(HomeTotals):
    role: Literal["RECIPIENT"] = "RECIPIENT"
    activity: PickupActivity

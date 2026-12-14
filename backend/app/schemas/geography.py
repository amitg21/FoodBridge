from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
    model_validator,
)

GeoId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")]
Latitude = Annotated[
    Decimal, Field(ge=-90, le=90, decimal_places=6, allow_inf_nan=False)
]
Longitude = Annotated[
    Decimal, Field(ge=-180, le=180, decimal_places=6, allow_inf_nan=False)
]
ReviewState = Literal[
    "NOT_SUBMITTED", "LEGACY_UNMAPPED", "SUBMITTED", "APPROVED", "REJECTED"
]
REAL_GEOGRAPHY_ID = "real"


class FixtureAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city_id: GeoId
    area_id: GeoId
    site_id: GeoId


class PinAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    city_id: GeoId
    area_id: GeoId
    source: Literal["demo", "real"]
    latitude: Latitude
    longitude: Longitude

    @field_serializer("latitude", "longitude", when_used="json")
    def serialize_coordinate(self, value: Decimal) -> float:
        return float(value)


class RealPinAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    source: Literal["real"]
    latitude: Latitude
    longitude: Longitude

    @field_serializer("latitude", "longitude", when_used="json")
    def serialize_coordinate(self, value: Decimal) -> float:
        return float(value)


LocationAssignment = FixtureAssignment | PinAssignment | RealPinAssignment


class GeoPoint(BaseModel):
    latitude: float
    longitude: float


class CatalogArea(BaseModel):
    id: GeoId
    label: str
    anchor: GeoPoint


class CatalogCity(BaseModel):
    id: GeoId
    label: str
    region: str
    centre: GeoPoint
    areas: list[CatalogArea]


class GeographyCatalog(BaseModel):
    version: Literal[1] = 1
    cities: list[CatalogCity]


class FixtureChoice(BaseModel):
    id: GeoId
    label: str
    address_private: str
    point: GeoPoint


class PlaceSearchResult(BaseModel):
    label: str
    point: GeoPoint


class OwnedLocationGeography(BaseModel):
    fixture: LocationAssignment | None
    publish_coarse_area: bool
    is_primary: bool


class PrimaryGeography(BaseModel):
    city_id: GeoId
    area_id: GeoId
    area_label: str
    marker: GeoPoint | None = Field(
        default=None, exclude_if=lambda marker: marker is None
    )


class VerificationSubmissionView(BaseModel):
    review_state: ReviewState
    primary: PrimaryGeography | None
    verification_version: int


class VerificationSubmissionResult(BaseModel):
    id: UUID
    review_state: ReviewState
    verification_status: Literal["PENDING", "VERIFIED", "REJECTED", "SUSPENDED"]
    verification_version: int


class GeographyFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    city_id: GeoId
    mode: Literal["nearby", "same_city"] = "nearby"
    origin: Literal["auto", "city_center", "area"] = "auto"
    origin_area_id: GeoId | None = None
    radius_km: int | None = None

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        if self.city_id == REAL_GEOGRAPHY_ID and (
            self.mode != "nearby" or self.origin != "auto"
        ):
            raise ValueError(
                "Real discovery uses the approved primary location and Nearby"
            )
        if (self.origin == "area") != (self.origin_area_id is not None):
            raise ValueError("Area origin requires an area in the selected city")
        if self.radius_km is not None and (
            self.mode == "same_city" or self.radius_km not in (5, 10, 25, 50)
        ):
            raise ValueError("Use a supported radius with Nearby")
        return self


class GeographicPageFilters(GeographyFilters):
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=10_000)


class DiscoveryGeography(BaseModel):
    city_id: GeoId
    area_id: GeoId
    area_label: str
    marker: GeoPoint
    distance_band: Literal["0–5 km", "5–10 km", "10–25 km", "25–50 km", "Over 50 km"]


class RecipientOrganisationCard(BaseModel):
    id: UUID
    display_name: str
    verification_status: Literal["VERIFIED"] = "VERIFIED"
    geography: DiscoveryGeography


class RecipientOrganisationPage(BaseModel):
    items: list[RecipientOrganisationCard]
    limit: int
    offset: int
    total: int


class PickupDirections(BaseModel):
    guidance: str
    destination: GeoPoint | None = None
    private_pin: GeoPoint | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

from decimal import Decimal
from typing import Annotated, Literal, Self
from unicodedata import category
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.schemas.auth import Credentials
from app.schemas.geography import (
    GeoPoint,
    LocationAssignment,
    PrimaryGeography,
    VerificationSubmissionView,
)

OrganisationType = Literal["DONOR", "RECIPIENT"]
VerificationState = Literal["PENDING", "VERIFIED", "REJECTED", "SUSPENDED"]
VerificationVersion = Annotated[int, Field(strict=True, ge=0, le=2**32 - 1)]
Decision = Literal["APPROVE", "REJECT", "SUSPEND"]
Reason = Literal[
    "REVIEW_COMPLETED",
    "ELIGIBILITY_CONFIRMED",
    "INCOMPLETE_INFORMATION",
    "POLICY_CONCERN",
]


def safe_text(value: str) -> str:
    if any(category(char) in {"Cc", "Cs"} for char in value):
        raise ValueError("Text contains unsupported characters")
    return value


OrganisationName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=160),
    AfterValidator(safe_text),
]
LocationLabel = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
    AfterValidator(safe_text),
]
Address = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255),
    AfterValidator(safe_text),
]
Latitude = Annotated[Decimal, Field(ge=-90, le=90, decimal_places=6)]
Longitude = Annotated[Decimal, Field(ge=-180, le=180, decimal_places=6)]


class OrganisationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: OrganisationName


class OrganisationCreate(OrganisationPatch):
    type: OrganisationType


class OrganisationView(BaseModel):
    id: UUID
    name: str
    type: OrganisationType
    verification_status: VerificationState
    verification_version: VerificationVersion
    verified_at: AwareDatetime | None


class OwnOrganisationView(BaseModel):
    organisation: OrganisationView
    membership_role: Literal["OWNER", "MEMBER"]
    location_review: VerificationSubmissionView


PickupPhone = Annotated[str, StringConstraints(pattern=r"^\+[1-9][0-9]{7,14}$")]


class OrganisationContact(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    name: OrganisationName | None = None
    phone: PickupPhone | None = None
    email: Annotated[str, Field(max_length=254)] | None = None
    share_phone: bool = Field(default=False, strict=True)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        return Credentials.normalize_email(value) if value is not None else None

    @model_validator(mode="after")
    def require_phone_to_share(self) -> Self:
        if self.share_phone and self.phone is None:
            raise ValueError("Enter a phone number to share it")
        return self


class OrganisationContactDetails(OrganisationContact):
    primary_location_label: LocationLabel | None = None


class SavedPrimaryLocation(BaseModel):
    id: UUID
    label: LocationLabel
    point: GeoPoint | None
    publish_coarse_area: bool


class VerificationSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fixture: LocationAssignment
    expected_verification_version: VerificationVersion
    location_id: UUID | None = None
    label: LocationLabel | None = None
    publish_coarse_area: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def require_location_or_label(self) -> Self:
        if (self.location_id is None) == (self.label is None):
            raise ValueError("Choose an owned location or name a new location")
        return self


class VerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Decision
    expected_status: VerificationState
    reason: Reason
    expected_version: VerificationVersion | None = Field(
        default=None,
        description="Required for new decisions. Omit only to replay a pre-0004 request.",
    )

    @field_validator("expected_version")
    @classmethod
    def reject_null_version(cls, version: int | None) -> int:
        if version is None:
            raise ValueError("The expected verification version cannot be null")
        return version


class VerificationResult(BaseModel):
    id: UUID
    verification_status: VerificationState
    verification_version: VerificationVersion
    verified_by: UUID
    verified_at: AwareDatetime


class VerificationQueueItem(BaseModel):
    id: UUID
    name: OrganisationName
    type: Literal["RECIPIENT"]
    verification_status: Literal["PENDING", "SUSPENDED"]
    verification_version: VerificationVersion
    submitted_at: AwareDatetime
    primary: PrimaryGeography


class VerificationQueue(BaseModel):
    items: list[VerificationQueueItem]
    next_offset: int | None


class LocationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organisation_id: UUID
    label: LocationLabel
    address_private: Address
    latitude: Latitude
    longitude: Longitude
    fixture: LocationAssignment | None = None
    publish_coarse_area: bool = Field(default=False, strict=True)


class LocationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: LocationLabel | None = None
    address_private: Address | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    fixture: LocationAssignment | None = None
    publish_coarse_area: bool | None = Field(default=None, strict=True)

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        changes = self.model_dump(exclude_unset=True)
        if not changes or any(value is None for value in changes.values()):
            raise ValueError("Provide at least one location field without null values")
        return self


class LocationView(BaseModel):
    id: UUID
    organisation_id: UUID
    label: str
    address_private: str
    latitude: float
    longitude: float


def location_page_integer(value: object) -> int:
    if type(value) is int:
        return value
    if (
        isinstance(value, str)
        and value.isascii()
        and value.isdecimal()
        and len(value) <= 5
    ):
        return int(value)
    raise ValueError("Use a decimal integer")


LocationPageInteger = Annotated[int, BeforeValidator(location_page_integer)]


class LocationFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    limit: LocationPageInteger = Field(default=20, ge=1, le=100)
    offset: LocationPageInteger = Field(default=0, ge=0, le=10_000)
    real_only: bool = False


class LocationSummary(BaseModel):
    id: UUID
    label: str


class LocationPage(BaseModel):
    items: list[LocationSummary]
    limit: int
    offset: int
    total: int

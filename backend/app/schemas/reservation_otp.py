from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, SecretStr, field_validator

from app.schemas.supply_demand import SupplyDemandContract

OtpDigits = Annotated[
    str, Field(strict=True, pattern=r"^[0-9]{6}$", min_length=6, max_length=6)
]


class IssueReservationOtp(SupplyDemandContract):
    expected_issuance_id: UUID | None


class VerifyReservationOtp(SupplyDemandContract):
    issuance_id: UUID
    code: SecretStr

    @field_validator("code")
    @classmethod
    def require_ascii_digits(cls, code: SecretStr) -> SecretStr:
        value = code.get_secret_value()
        if len(value) != 6 or not value.isascii() or not value.isdigit():
            raise ValueError("Expected six ASCII digits")
        return code


class ReservationOtpStatus(SupplyDemandContract):
    id: UUID
    state: Literal["NOT_ISSUED", "CURRENT", "EXPIRED", "INVALIDATED"]
    issuance_id: UUID | None
    issued_at: AwareDatetime | None
    expires_at: AwareDatetime | None
    issue_limit_until: AwareDatetime | None
    attempt_limit_until: AwareDatetime | None
    server_time: AwareDatetime


class ReservationOtpIssued(SupplyDemandContract):
    id: UUID
    issuance_id: UUID
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    code: OtpDigits | None = Field(repr=False)


class ReservationCompleted(SupplyDemandContract):
    id: UUID
    lifecycle: Literal["COMPLETED"] = "COMPLETED"
    completed_at: AwareDatetime

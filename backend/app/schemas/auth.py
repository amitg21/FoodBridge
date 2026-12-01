import re
import unicodedata
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

LOCAL_PART = re.compile(
    r"[a-z0-9!#$%&'*+/=?^_\x60{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_\x60{|}~-]+)*", re.ASCII
)
DOMAIN_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)
REFRESH_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    email: Annotated[str, Field(max_length=320)]
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        trimmed = value.strip()
        email = trimmed.lower()
        local, _, domain = email.rpartition("@")
        labels = domain.split(".")
        if (
            not trimmed.isascii()
            or len(email) > 254
            or len(local) > 64
            or not LOCAL_PART.fullmatch(local)
            or len(labels) < 2
            or any(not DOMAIN_LABEL.fullmatch(label) for label in labels)
        ):
            raise ValueError("Enter a valid email address")
        return email

    @field_validator("password")
    @classmethod
    def validate_password_characters(cls, value: SecretStr) -> SecretStr:
        if any(
            unicodedata.category(c) in {"Cc", "Cs"} for c in value.get_secret_value()
        ):
            raise ValueError("Password contains unsupported characters")
        return value


class NewAccount(Credentials):
    password: Annotated[SecretStr, Field(min_length=15, max_length=128)]
    display_name: Annotated[str, Field(max_length=128)]

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str) -> str:
        name = value.strip()
        if not 1 <= len(name) <= 120 or any(
            unicodedata.category(c) in {"Cc", "Cs"} for c in name
        ):
            raise ValueError("Enter a valid display name")
        return name


class Registration(NewAccount):
    role: Literal["DONOR", "RECIPIENT"]


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    refresh_token: Annotated[SecretStr, Field(min_length=43, max_length=43)]

    @field_validator("refresh_token")
    @classmethod
    def validate_encoding(cls, value: SecretStr) -> SecretStr:
        if not REFRESH_TOKEN.fullmatch(value.get_secret_value()):
            raise ValueError("Invalid refresh token format")
        return value


class Account(BaseModel):
    id: str
    email: str
    display_name: str
    role: Literal["DONOR", "RECIPIENT", "COLLECTOR", "ADMIN"]


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int

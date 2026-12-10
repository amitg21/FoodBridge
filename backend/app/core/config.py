from base64 import urlsafe_b64decode, urlsafe_b64encode
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, StringConstraints, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_ENV,
        env_file_encoding="utf-8-sig",
        env_prefix="DB_",
        extra="ignore",
        hide_input_in_errors=True,
    )

    host: NonEmptyText = "127.0.0.1"
    port: int = Field(default=3306, ge=1, le=65535)
    name: NonEmptyText
    user: NonEmptyText
    password: SecretStr

    @field_validator("user")
    @classmethod
    def reject_root(cls, user: str) -> str:
        if user.casefold() == "root":
            raise ValueError("Use a dedicated MySQL account")
        return user

    @field_validator("password")
    @classmethod
    def require_password(cls, password: SecretStr) -> SecretStr:
        if password.get_secret_value().strip().casefold() in {
            "",
            "changeme",
            "replace-me",
            "your-password",
        }:
            raise ValueError("Set the dedicated MySQL account password")
        return password


class DemoSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_ENV,
        env_file_encoding="utf-8-sig",
        extra="ignore",
        env_prefix="FOODBRIDGE_",
        hide_input_in_errors=True,
    )
    demo_mode: bool = False


class AuthSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_ENV,
        env_file_encoding="utf-8-sig",
        extra="ignore",
        hide_input_in_errors=True,
    )

    jwt_secret: SecretStr
    jwt_algorithm: Literal["HS256"] = "HS256"
    access_token_minutes: int = Field(default=15, ge=1, le=15)
    refresh_token_days: int = Field(default=7, ge=1, le=7)

    @field_validator("jwt_secret")
    @classmethod
    def validate_signing_key(cls, secret: SecretStr) -> SecretStr:
        value = secret.get_secret_value()
        if len(value) == 43 and value.isascii():
            key = (
                urlsafe_b64decode(value + "=")
                if all(char.isalnum() or char in "-_" for char in value)
                else b""
            )
            if (
                len(key) == 32
                and len(set(key)) >= 16
                and urlsafe_b64encode(key).decode().rstrip("=") == value
            ):
                return secret
        raise ValueError(
            "Generate a 32-byte signing key with secrets.token_urlsafe(32)"
        )

    def signing_key(self) -> bytes:
        return urlsafe_b64decode(self.jwt_secret.get_secret_value() + "=")


class OtpSettings(BaseSettings):
    model_config = AuthSettings.model_config

    otp_secret: SecretStr

    @field_validator("otp_secret")
    @classmethod
    def validate_otp_key(cls, secret: SecretStr) -> SecretStr:
        return AuthSettings.validate_signing_key(secret)

    def key(self) -> bytes:
        return urlsafe_b64decode(self.otp_secret.get_secret_value() + "=")


def load_test_database_settings() -> DatabaseSettings:
    settings = DatabaseSettings(_env_prefix="TEST_DB_")
    if (settings.host, settings.name, settings.user) != (
        "127.0.0.1",
        "foodbridge_test",
        "foodbridge_test",
    ):
        raise ValueError(
            "MySQL tests require the isolated local FoodBridge test schema and account"
        )
    return settings

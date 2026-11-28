from pathlib import Path
from typing import Annotated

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

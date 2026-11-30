import os
from secrets import token_urlsafe

import pytest

from app.core.config import AuthSettings, DatabaseSettings


@pytest.fixture(autouse=True)
def isolate_unit_database_settings(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    if request.node.get_closest_marker("mysql") is not None:
        return

    monkeypatch.setitem(DatabaseSettings.model_config, "env_file", None)
    monkeypatch.setitem(AuthSettings.model_config, "env_file", None)
    for name in os.environ:
        if name.upper().startswith(("DB_", "TEST_DB_", "JWT_")) or name.upper() in {
            "ACCESS_TOKEN_MINUTES",
            "REFRESH_TOKEN_DAYS",
            "OTP_HMAC_SECRET",
        }:
            monkeypatch.delenv(name)


@pytest.fixture
def configured_auth_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", token_urlsafe(32))
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("ACCESS_TOKEN_MINUTES", "15")
    monkeypatch.setenv("REFRESH_TOKEN_DAYS", "7")

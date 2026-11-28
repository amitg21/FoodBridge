import os

import pytest

from app.core.config import DatabaseSettings


@pytest.fixture(autouse=True)
def isolate_unit_database_settings(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    if request.node.get_closest_marker("mysql") is not None:
        return

    monkeypatch.setitem(DatabaseSettings.model_config, "env_file", None)
    for name in os.environ:
        if name.upper().startswith(("DB_", "TEST_DB_")) or name.upper() in {
            "JWT_SECRET",
            "OTP_HMAC_SECRET",
        }:
            monkeypatch.delenv(name)

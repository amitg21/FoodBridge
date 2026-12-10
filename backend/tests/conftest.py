import os
from argparse import Namespace
from pathlib import Path
from secrets import token_urlsafe

import pytest
from alembic.config import Config

from alembic import command
from app.core.config import (
    AuthSettings,
    DatabaseSettings,
    OtpSettings,
    load_test_database_settings,
)
from app.core.database import Database


@pytest.fixture(autouse=True)
def isolate_unit_database_settings(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    if request.node.get_closest_marker("mysql") is not None:
        return

    monkeypatch.setitem(DatabaseSettings.model_config, "env_file", None)
    monkeypatch.setitem(AuthSettings.model_config, "env_file", None)
    monkeypatch.setitem(OtpSettings.model_config, "env_file", None)
    for name in os.environ:
        if name.upper().startswith(("DB_", "TEST_DB_", "JWT_")) or name.upper() in {
            "ACCESS_TOKEN_MINUTES",
            "REFRESH_TOKEN_DAYS",
            "OTP_SECRET",
        }:
            monkeypatch.delenv(name)


@pytest.fixture
def configured_auth_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", token_urlsafe(32))
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("ACCESS_TOKEN_MINUTES", "15")
    monkeypatch.setenv("REFRESH_TOKEN_DAYS", "7")


@pytest.fixture(scope="module")
def auth_database():
    settings = load_test_database_settings()
    assert settings.port == 3306
    database = Database(settings)
    try:
        with database.engine.connect() as connection:
            assert connection.exec_driver_sql(
                "SELECT DATABASE(), CURRENT_USER()"
            ).one() == ("foodbridge_test", "foodbridge_test@127.0.0.1")
        command.upgrade(
            Config(
                str(Path(__file__).resolve().parents[1] / "alembic.ini"),
                cmd_opts=Namespace(x=["target=test"]),
            ),
            "head",
        )
        yield database
    finally:
        database.engine.dispose()

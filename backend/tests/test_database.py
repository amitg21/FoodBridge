from pathlib import Path
from unittest.mock import Mock

import pymysql
import pytest
from pydantic import ValidationError

from app.core.config import ROOT_ENV, DatabaseSettings, load_test_database_settings
from app.core.database import build_engine, database_url


def test_env_file_path_and_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert ROOT_ENV == Path(__file__).resolve().parents[2] / ".env"
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DB_NAME=foodbridge_dev\nDB_USER=foodbridge_app\nDB_PASSWORD='fake@:/#%value'\n"
        "OPTIONAL_INTEGRATION=false\n",
        encoding="utf-8-sig",
    )
    monkeypatch.setitem(DatabaseSettings.model_config, "env_file", env_file)
    other_directory = tmp_path / "startup"
    other_directory.mkdir()
    monkeypatch.chdir(other_directory)
    monkeypatch.setenv("DB_PORT", "3330")

    settings = DatabaseSettings()
    url = database_url(settings)
    assert (url.drivername, url.database, url.port) == (
        "mysql+pymysql",
        "foodbridge_dev",
        3330,
    )
    assert url.password == "fake@:/#%value"
    assert url.query["charset"] == "utf8mb4"
    assert "fake@:/#%value" not in repr(settings)
    assert "fake@:/#%value" not in str(url)


@pytest.mark.parametrize(
    ("key", "value"), [("DB_USER", "ROOT"), ("DB_PASSWORD", " "), ("DB_PORT", "65536")]
)
def test_rejects_invalid_database_settings(
    key: str, value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DB_NAME", "foodbridge_dev")
    monkeypatch.setenv("DB_USER", "foodbridge_app")
    monkeypatch.setenv("DB_PASSWORD", "fake-unit-value")
    monkeypatch.setenv(key, value)

    with pytest.raises(ValidationError):
        DatabaseSettings()


def test_test_settings_never_use_application_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DB_NAME", "foodbridge_dev")
    monkeypatch.setenv("DB_USER", "foodbridge_app")
    monkeypatch.setenv("DB_PASSWORD", "fake-unit-value")

    with pytest.raises(ValidationError):
        load_test_database_settings()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("TEST_DB_NAME", "foodbridge_dev"),
        ("TEST_DB_USER", "foodbridge_app"),
        ("TEST_DB_HOST", "db.example.invalid"),
    ],
)
def test_test_settings_reject_nonisolated_targets(
    key: str, value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TEST_DB_NAME", "foodbridge_test")
    monkeypatch.setenv("TEST_DB_USER", "foodbridge_test")
    monkeypatch.setenv("TEST_DB_PASSWORD", "fake-test-value")
    assert load_test_database_settings().name == "foodbridge_test"
    monkeypatch.setenv(key, value)

    with pytest.raises(ValueError, match="isolated local"):
        load_test_database_settings()


def test_engine_is_pooled_and_connects_lazily(monkeypatch: pytest.MonkeyPatch) -> None:
    connect = Mock()
    monkeypatch.setattr(pymysql, "connect", connect)
    monkeypatch.setenv("DB_NAME", "foodbridge_dev")
    monkeypatch.setenv("DB_USER", "foodbridge_app")
    monkeypatch.setenv("DB_PASSWORD", "fake-unit-value")

    engine = build_engine(DatabaseSettings())
    try:
        connect.assert_not_called()
        assert engine.pool.size() == 5
    finally:
        engine.dispose()

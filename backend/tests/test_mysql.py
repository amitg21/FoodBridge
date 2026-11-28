from argparse import Namespace
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from alembic import command
from app.core.config import DatabaseSettings, load_test_database_settings
from app.core.database import Database
from app.main import app

pytestmark = pytest.mark.mysql


def test_app_account_authentication_and_readiness() -> None:
    try:
        settings = DatabaseSettings()
    except ValueError, OSError:
        pytest.fail(
            "Configure DB_* in the root .env as described in README.md.", pytrace=False
        )

    assert (settings.host, settings.user) == ("127.0.0.1", "foodbridge_app")
    database = Database(settings)
    try:
        with database.sessions() as session:
            try:
                server_version, schema, account, charset, engine = session.execute(
                    text(
                        "SELECT VERSION(), DATABASE(), CURRENT_USER(), "
                        "@@character_set_database, @@default_storage_engine"
                    )
                ).one()
            except SQLAlchemyError:
                pytest.fail(
                    "The dedicated app account could not query local MySQL.",
                    pytrace=False,
                )
        assert server_version
        assert schema == settings.name
        assert account.split("@", 1)[0] == "foodbridge_app"
        assert charset == "utf8mb4"
        assert engine.lower() == "innodb"
        assert database.engine.pool.checkedout() == 0
    finally:
        database.engine.dispose()

    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
        response = client.get("/api/v1/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


def test_alembic_upgrade_on_isolated_mysql() -> None:
    try:
        settings = load_test_database_settings()
    except ValueError, OSError:
        pytest.fail(
            "Configure the isolated TEST_DB_* values as described in README.md.",
            pytrace=False,
        )

    config = Config(
        str(Path(__file__).resolve().parents[1] / "alembic.ini"),
        cmd_opts=Namespace(x=["target=test"]),
    )
    try:
        command.upgrade(config, "head")
        command.upgrade(config, "head")
    except SQLAlchemyError:
        pytest.fail(
            "Alembic could not upgrade the isolated MySQL test schema.", pytrace=False
        )

    database = Database(settings)
    try:
        with database.sessions() as session:
            assert (
                session.scalar(text("SELECT version_num FROM alembic_version"))
                == "0001"
            )
    finally:
        database.engine.dispose()

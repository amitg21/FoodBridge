from sqlalchemy import text

from alembic import context
from app.core.config import DatabaseSettings, load_test_database_settings
from app.core.database import build_engine
from app.models import Base

MIGRATION_TARGETS = {
    "app": ("foodbridge_dev", "foodbridge_migrate"),
    "test": ("foodbridge_test", "foodbridge_test"),
}


def run_online(target: str) -> None:
    try:
        settings = (
            load_test_database_settings() if target == "test" else DatabaseSettings()
        )
    except ValueError, OSError:
        raise SystemExit(
            f"Invalid or missing database settings for Alembic target '{target}'."
        ) from None

    expected_schema, expected_user = MIGRATION_TARGETS[target]
    if (settings.host, settings.port, settings.name, settings.user) != (
        "127.0.0.1",
        3306,
        expected_schema,
        expected_user,
    ):
        raise SystemExit(
            f"Alembic target '{target}' requires its dedicated local migration account."
        )

    engine = build_engine(settings)
    try:
        with engine.connect() as connection:
            schema, account = connection.execute(
                text("SELECT DATABASE(), CURRENT_USER()")
            ).one()
            if (schema, account) != (expected_schema, f"{expected_user}@127.0.0.1"):
                raise SystemExit(
                    f"Alembic target '{target}' authenticated to an unexpected schema or account."
                )
            connection.rollback()

            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


target = context.get_x_argument(as_dictionary=True).get("target", "app")
if target not in MIGRATION_TARGETS:
    raise SystemExit("Alembic target must be 'app' or 'test'.")

if context.is_offline_mode():
    context.configure(
        dialect_name="mysql", target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    run_online(target)

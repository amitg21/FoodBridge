from sqlalchemy import text

from alembic import context
from app.core.config import (
    DatabaseSettings,
    hosted_requested,
    load_showcase_database_settings,
    load_test_database_settings,
)
from app.core.database import build_engine
from app.models import Base

MIGRATION_TARGETS = {
    "app": ("foodbridge_dev", "foodbridge_migrate"),
    "test": ("foodbridge_test", "foodbridge_test"),
}


def run_online(target: str) -> None:
    hosted = target == "showcase"
    try:
        if hosted:
            settings = load_showcase_database_settings(migration=True)
        else:
            settings = (
                load_test_database_settings()
                if target == "test"
                else DatabaseSettings()
            )
    except ValueError, OSError:
        raise SystemExit(
            f"Invalid or missing database settings for Alembic target '{target}'."
        ) from None

    if hosted:
        expected_schema, expected_account = settings.name, f"{settings.user}@%"
    else:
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
        expected_account = f"{expected_user}@127.0.0.1"

    engine = build_engine(settings, hosted=True) if hosted else build_engine(settings)
    try:
        with engine.connect() as connection:
            schema, account = connection.execute(
                text("SELECT DATABASE(), CURRENT_USER()")
            ).one()
            if (schema, account) != (expected_schema, expected_account):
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
if target == "showcase":
    if (
        not context.config.attributes.get("showcase_forward_only")
        or context.is_offline_mode()
    ):
        raise SystemExit(
            "Use python -m app.cli.migrate_showcase for hosted migrations."
        )
elif target not in MIGRATION_TARGETS:
    raise SystemExit("Alembic target must be 'app', 'test' or 'showcase'.")
elif hosted_requested():
    raise SystemExit("Local Alembic targets are disabled in the hosted environment.")

if context.is_offline_mode():
    context.configure(
        dialect_name="mysql", target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    run_online(target)

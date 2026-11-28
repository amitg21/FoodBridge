from sqlalchemy import text

from alembic import context
from app.core.config import DatabaseSettings, load_test_database_settings
from app.core.database import build_engine
from app.models.base import Base


def run_online(target: str) -> None:
    try:
        settings = (
            load_test_database_settings() if target == "test" else DatabaseSettings()
        )
    except ValueError, OSError:
        raise SystemExit(
            f"Invalid or missing database settings for Alembic target '{target}'."
        ) from None

    engine = build_engine(settings)
    try:
        with engine.connect() as connection:
            if target == "test":
                schema, account = connection.execute(
                    text("SELECT DATABASE(), CURRENT_USER()")
                ).one()
                if (
                    schema != "foodbridge_test"
                    or account.split("@", 1)[0] != "foodbridge_test"
                ):
                    raise SystemExit(
                        "Refusing to migrate outside the isolated FoodBridge test schema and account."
                    )
                connection.rollback()

            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


target = context.get_x_argument(as_dictionary=True).get("target", "app")
if target not in {"app", "test"}:
    raise SystemExit("Alembic target must be 'app' or 'test'.")

if context.is_offline_mode():
    context.configure(
        dialect_name="mysql", target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    run_online(target)

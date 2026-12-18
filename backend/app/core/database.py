from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import DatabaseSettings

SCHEMA_REVISION = "0013"


def database_url(settings: DatabaseSettings) -> URL:
    return URL.create(
        "mysql+pymysql",
        username=settings.user,
        password=settings.password.get_secret_value(),
        host=settings.host,
        port=settings.port,
        database=settings.name,
        query={"charset": "utf8mb4"},
    )


def build_engine(settings: DatabaseSettings, *, hosted: bool = False) -> Engine:
    return create_engine(
        database_url(settings),
        **(
            {"poolclass": NullPool}
            if hosted
            else {
                "pool_pre_ping": True,
                "pool_recycle": 1800,
                "pool_size": 5,
                "max_overflow": 5,
                "pool_timeout": 3,
            }
        ),
        connect_args={"connect_timeout": 3, "read_timeout": 3, "write_timeout": 3},
        hide_parameters=True,
    )


class Database:
    def __init__(self, settings: DatabaseSettings, *, hosted: bool = False) -> None:
        self.settings = settings
        self.hosted = hosted
        self.engine = (
            build_engine(settings, hosted=True) if hosted else build_engine(settings)
        )
        self.sessions = sessionmaker(self.engine)

    def is_ready(self) -> bool:
        try:
            with self.engine.connect() as connection:
                if self.hosted:
                    return tuple(
                        connection.exec_driver_sql(
                            "SELECT DATABASE(), CURRENT_USER()"
                        ).one()
                    ) == (self.settings.name, f"{self.settings.user}@%")
                return connection.scalar(text("SELECT 1")) == 1
        except SQLAlchemyError:
            return False

    def schema_is_current(self) -> bool:
        try:
            with self.engine.connect() as connection:
                revisions = connection.scalars(
                    text("SELECT version_num FROM alembic_version")
                )
                return revisions.all() == [SCHEMA_REVISION]
        except SQLAlchemyError:
            return False

from asyncio import Event, create_task
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import ValidationError

from app.api.v1.auth import handle_auth_error
from app.api.v1.auth import router as auth_router
from app.api.v1.donations import router as donations_router
from app.api.v1.geography import router as geography_router
from app.api.v1.health import router as health_router
from app.api.v1.home import router as home_router
from app.api.v1.organisations import router as organisations_router
from app.api.v1.ready import router as ready_router
from app.api.v1.reservations import router as reservations_router
from app.core.auth_security import AuthError
from app.core.config import AuthSettings, DatabaseSettings, DemoSettings, OtpSettings
from app.core.database import Database
from app.services.auth import AuthService
from app.services.maintenance import maintain


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        settings = DatabaseSettings()
    except ValidationError, OSError:
        database = None
    else:
        database = Database(settings)

    app.state.database = database
    app.state.demo_mode = False
    if (
        database is not None
        and settings.host == "127.0.0.1"
        and settings.name == "foodbridge_dev"
    ):
        try:
            app.state.demo_mode = DemoSettings().demo_mode
        except ValidationError, OSError:
            pass
    worker = None
    stop = Event()
    try:
        app.state.auth = None
        app.state.otp_key = None
        try:
            auth_settings = AuthSettings()
        except ValidationError, OSError:
            pass
        else:
            if database is not None:
                app.state.auth = AuthService(database, auth_settings)
                try:
                    otp_settings = OtpSettings()
                except ValidationError, OSError:
                    pass
                else:
                    if otp_settings.key() != auth_settings.signing_key():
                        app.state.otp_key = otp_settings.key()
        if database is not None and app.state.demo_mode:
            worker = create_task(maintain(database, stop))
        yield
    finally:
        stop.set()
        if worker is not None:
            await worker
        if database is not None:
            database.engine.dispose()


app = FastAPI(title="FoodBridge API", lifespan=lifespan)
app.add_exception_handler(AuthError, handle_auth_error)
app.include_router(health_router, prefix="/api/v1")
app.include_router(ready_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(home_router, prefix="/api/v1")
app.include_router(organisations_router, prefix="/api/v1")
app.include_router(geography_router, prefix="/api/v1")
app.include_router(donations_router, prefix="/api/v1")
app.include_router(reservations_router, prefix="/api/v1")

from asyncio import Event, create_task
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from pydantic import ValidationError
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.v1.auth import auth_error_response, handle_auth_error
from app.api.v1.auth import router as auth_router
from app.api.v1.donations import router as donations_router
from app.api.v1.geography import router as geography_router
from app.api.v1.health import router as health_router
from app.api.v1.home import router as home_router
from app.api.v1.organisations import router as organisations_router
from app.api.v1.ready import router as ready_router
from app.api.v1.reservations import router as reservations_router
from app.core.auth_security import AuthError
from app.core.config import (
    AuthSettings,
    DatabaseSettings,
    DemoSettings,
    HostedSettings,
    OtpSettings,
    hosted_requested,
    load_showcase_database_settings,
)
from app.core.database import Database
from app.services.auth import AuthService
from app.services.maintenance import RequestMaintenance, maintain


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    hosted = hosted_requested()
    app.state.hosted = hosted
    app.state.public_host = None
    app.state.request_maintenance = None
    try:
        if hosted:
            app.state.public_host = HostedSettings().public_host
            settings = load_showcase_database_settings()
        else:
            settings = DatabaseSettings()
    except ValueError, OSError:
        database = None
    else:
        database = Database(settings, hosted=True) if hosted else Database(settings)

    app.state.database = database
    app.state.demo_mode = False
    if (
        database is not None
        and not hosted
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
        auth_options = {"_env_file": None} if hosted else {}
        try:
            auth_settings = AuthSettings(**auth_options)
        except ValidationError, OSError:
            pass
        else:
            if database is not None:
                app.state.auth = AuthService(database, auth_settings)
                try:
                    otp_settings = OtpSettings(**auth_options)
                except ValidationError, OSError:
                    pass
                else:
                    if otp_settings.key() != auth_settings.signing_key():
                        app.state.otp_key = otp_settings.key()
        if database is not None and app.state.demo_mode:
            worker = create_task(maintain(database, stop))
        if database is not None and hosted:
            app.state.request_maintenance = RequestMaintenance(database)
        yield
    finally:
        stop.set()
        if worker is not None:
            await worker
        if database is not None:
            database.engine.dispose()


class HostedIngress:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not getattr(scope["app"].state, "hosted", False):
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive)
        hosts = request.headers.getlist("host")
        path = scope["path"]
        public_host = request.app.state.public_host
        if (
            request.method == "GET"
            and path == "/api/v1/ready"
            and hosts == ["healthcheck.railway.app"]
        ) or (path == "/api/v1/health" and public_host is None):
            await self.app(scope, receive, send)
            return

        if hosts != [public_host] or not path.startswith("/api/v1/"):
            error = AuthError(404, "NOT_FOUND", "Resource not found.")
        # Railway terminates TLS. Uvicorn proxy processing stays off, and auth
        # throttles never derive their identity from a forwarded IP header.
        elif request.headers.getlist("x-forwarded-proto") != ["https"]:
            error = AuthError(403, "FORBIDDEN", "HTTPS is required.")
        else:
            await self.app({**scope, "scheme": "https"}, receive, send)
            return
        await auth_error_response(error)(scope, receive, send)


app = FastAPI(title="FoodBridge API", lifespan=lifespan)
app.add_middleware(HostedIngress)
app.add_exception_handler(AuthError, handle_auth_error)
app.include_router(health_router, prefix="/api/v1")
app.include_router(ready_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(home_router, prefix="/api/v1")
app.include_router(organisations_router, prefix="/api/v1")
app.include_router(geography_router, prefix="/api/v1")
app.include_router(donations_router, prefix="/api/v1")
app.include_router(reservations_router, prefix="/api/v1")

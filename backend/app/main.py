from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import ValidationError

from app.api.v1.health import router as health_router
from app.api.v1.ready import router as ready_router
from app.core.config import DatabaseSettings
from app.core.database import Database


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        settings = DatabaseSettings()
    except ValidationError, OSError:
        database = None
    else:
        database = Database(settings)

    app.state.database = database
    try:
        yield
    finally:
        if database is not None:
            database.engine.dispose()


app = FastAPI(title="FoodBridge API", lifespan=lifespan)
app.include_router(health_router, prefix="/api/v1")
app.include_router(ready_router, prefix="/api/v1")

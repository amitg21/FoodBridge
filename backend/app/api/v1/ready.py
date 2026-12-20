from uuid import uuid4

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.api.v1 import showcase_workflow
from app.core.database import Database
from app.schemas.readiness import (
    ReadinessError,
    ReadinessErrorResponse,
    ReadinessResponse,
)

router = APIRouter(tags=["health"])


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessErrorResponse}},
)
def ready(request: Request) -> ReadinessResponse | JSONResponse:
    database: Database | None = request.app.state.database
    database_ready = database is not None and database.is_ready()
    if not database_ready:
        message = "Database is unavailable."
    elif request.app.state.auth is None:
        message = "Authentication is unavailable."
    elif showcase_workflow(request) and not database.schema_is_current():
        message = "The database schema needs to be updated."
    elif showcase_workflow(request) and request.app.state.otp_key is None:
        message = "Pickup confirmation is unavailable."
    else:
        return ReadinessResponse()
    response = ReadinessErrorResponse(
        error=ReadinessError(message=message, request_id=uuid4().hex)
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=response.model_dump()
    )

from uuid import uuid4

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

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
    if database_ready and request.app.state.auth is not None:
        return ReadinessResponse()

    message = (
        "Authentication is unavailable."
        if database_ready
        else "Database is unavailable."
    )
    response = ReadinessErrorResponse(
        error=ReadinessError(message=message, request_id=uuid4().hex)
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=response.model_dump()
    )

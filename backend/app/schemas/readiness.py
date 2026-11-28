from typing import Literal

from pydantic import BaseModel, Field


class ReadinessResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadinessError(BaseModel):
    code: Literal["DEPENDENCY_UNAVAILABLE"] = "DEPENDENCY_UNAVAILABLE"
    message: str = "Database is unavailable."
    details: list[str] = Field(default_factory=list)
    request_id: str


class ReadinessErrorResponse(BaseModel):
    error: ReadinessError

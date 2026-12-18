from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import SQLAlchemyError
from starlette.types import Message

from app.api.v1 import hosted_showcase, local_demo
from app.core.auth_security import AuthError, access_identity, invalid_auth
from app.models import User
from app.schemas.auth import (
    Account,
    Credentials,
    RefreshRequest,
    Registration,
    TokenPair,
)
from app.services.auth import AuthService, account_view


def auth_error_response(error: AuthError) -> JSONResponse:
    headers = {"Cache-Control": "no-store"}
    if error.status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if error.retry_after is not None:
        headers["Retry-After"] = str(error.retry_after)
    return JSONResponse(
        status_code=error.status,
        content={
            "error": {
                "code": error.code,
                "message": str(error),
                "details": [],
                "request_id": uuid4().hex,
            }
        },
        headers=headers,
    )


async def handle_auth_error(_request: Request, error: AuthError) -> JSONResponse:
    return auth_error_response(error)


class AuthRoute(APIRoute):
    unavailable_message = "Authentication is unavailable."

    def body_limit(self) -> int:
        return 8192

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def route(request: Request) -> Response:
            try:
                if request.method in {"POST", "PATCH"}:
                    # Limit the stream before FastAPI parses JSON, including chunked bodies.
                    body = bytearray()
                    async for chunk in request.stream():
                        if len(body) + len(chunk) > self.body_limit():
                            raise AuthError(
                                413, "REQUEST_TOO_LARGE", "Request body is too large."
                            )
                        body.extend(chunk)

                    async def receive() -> Message:
                        return {
                            "type": "http.request",
                            "body": bytes(body),
                            "more_body": False,
                        }

                    request = Request(request.scope, receive)
                response = await handle(request)
            except RequestValidationError:
                return auth_error_response(
                    AuthError(422, "INVALID_INPUT", "Invalid request input.")
                )
            except SQLAlchemyError:
                return auth_error_response(
                    AuthError(503, "DEPENDENCY_UNAVAILABLE", self.unavailable_message)
                )
            response.headers["Cache-Control"] = "no-store"
            return response

        return route


router = APIRouter(tags=["authentication"], route_class=AuthRoute)
bearer = HTTPBearer(auto_error=False)


def get_auth(request: Request) -> AuthService:
    if getattr(request.app.state, "demo_mode", False) and not local_demo(request):
        raise AuthError(404, "NOT_FOUND", "Resource not found.")
    auth = request.app.state.auth
    if auth is None or (hosted_showcase(request) and request.app.state.otp_key is None):
        raise AuthError(503, "DEPENDENCY_UNAVAILABLE", "Authentication is unavailable.")
    return auth


Authentication = Annotated[AuthService, Depends(get_auth)]


def get_current_user(
    auth: Authentication,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    request: Request,
    background: BackgroundTasks,
) -> User:
    if credentials is None:
        raise invalid_auth()
    user = auth.current_user(credentials.credentials)
    maintenance = getattr(request.app.state, "request_maintenance", None)
    if maintenance is not None:
        background.add_task(maintenance.run_if_due)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def client_ip(request: Request) -> str:
    if hosted_showcase(request):
        # Shared per-action quotas cannot be evaded by varying proxy headers.
        return "railway-showcase"
    return request.client.host if request.client else "unknown"


@router.post("/auth/register", status_code=201)
def register(body: Registration, request: Request, auth: Authentication) -> Account:
    return auth.register(body, client_ip(request))


@router.post("/auth/login")
def login(body: Credentials, request: Request, auth: Authentication) -> TokenPair:
    return auth.login(body, client_ip(request))


@router.post("/auth/refresh")
def refresh(body: RefreshRequest, request: Request, auth: Authentication) -> TokenPair:
    return auth.refresh(body.refresh_token, client_ip(request))


@router.post("/auth/logout", status_code=204)
def logout(
    body: RefreshRequest,
    request: Request,
    auth: Authentication,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Response:
    if credentials is None:
        raise invalid_auth()
    user_id, _ = access_identity(
        auth.settings, credentials.credentials, allow_expired=True
    )
    auth.logout(user_id, body.refresh_token, client_ip(request))
    return Response(status_code=204)


@router.get("/users/me")
def me(user: CurrentUser) -> Account:
    return account_view(user)

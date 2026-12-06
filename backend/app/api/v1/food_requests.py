from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.v1.auth import Authentication, AuthRoute, CurrentUser
from app.api.v1.organisations import IdempotencyHeader
from app.schemas.food_requests import (
    CancelFoodRequest,
    FoodRequestCancelled,
    FoodRequestCreated,
    FoodRequestDetail,
    FoodRequestFilters,
    FoodRequestPage,
    FoodRequestPatch,
)
from app.schemas.supply_demand import (
    FoodRequestCreate,
    SupplyDemandContract,
    load_request_object,
)
from app.services.food_requests import FoodRequestService, invalid_input


class FoodRequestRoute(AuthRoute):
    unavailable_message = "Food request service is unavailable."


router = APIRouter(
    prefix="/requests", tags=["food requests"], route_class=FoodRequestRoute
)


def get_food_requests(auth: Authentication) -> FoodRequestService:
    return FoodRequestService(auth.database)


def request_key(request: Request, key: IdempotencyHeader) -> str:
    if len(request.headers.getlist("Idempotency-Key")) != 1:
        raise invalid_input()
    return key


async def parse_body[Body: SupplyDemandContract](
    request: Request, parse: Callable[[str], Body]
) -> Body:
    try:
        return parse((await request.body()).decode("utf-8"))
    except ValueError:
        raise invalid_input() from None


async def raw_create(request: Request) -> FoodRequestCreate:
    return await parse_body(request, FoodRequestCreate.from_json_body)


async def raw_patch(request: Request) -> FoodRequestPatch:
    return await parse_body(request, FoodRequestPatch.from_json_body)


async def empty_cancel_body(request: Request) -> CancelFoodRequest:
    return await parse_body(
        request,
        lambda body: CancelFoodRequest.model_validate(load_request_object(body)),
    )


def body_schema(model: type[SupplyDemandContract]) -> dict:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema()}},
        }
    }


FoodRequests = Annotated[FoodRequestService, Depends(get_food_requests)]
RequestKey = Annotated[str, Depends(request_key)]
REPLAY_HEADER = {"schema": {"type": "string", "enum": ["true", "false"]}}


@router.post(
    "",
    status_code=201,
    openapi_extra=body_schema(FoodRequestCreate),
    responses={
        201: {
            "headers": {
                "Location": {"schema": {"type": "string"}},
                "Idempotency-Replayed": REPLAY_HEADER,
            }
        }
    },
)
def create_food_request(
    user: CurrentUser,
    key: RequestKey,
    body: Annotated[FoodRequestCreate, Depends(raw_create)],
    service: FoodRequests,
    response: Response,
) -> FoodRequestCreated:
    receipt, replayed = service.create(user.id, key, body)
    response.headers["Location"] = f"/api/v1/requests/{receipt.id}"
    response.headers["Idempotency-Replayed"] = "true" if replayed else "false"
    return receipt


@router.get("")
def list_food_requests(
    filters: Annotated[FoodRequestFilters, Query()],
    user: CurrentUser,
    service: FoodRequests,
) -> FoodRequestPage:
    return service.list(user.id, filters)


@router.get("/{request_id}")
def get_food_request(
    request_id: UUID, user: CurrentUser, service: FoodRequests
) -> FoodRequestDetail:
    return service.get(user.id, request_id)


@router.patch("/{request_id}", openapi_extra=body_schema(FoodRequestPatch))
def patch_food_request(
    request_id: UUID,
    user: CurrentUser,
    body: Annotated[FoodRequestPatch, Depends(raw_patch)],
    service: FoodRequests,
) -> FoodRequestDetail:
    return service.update(user.id, request_id, body)


@router.post(
    "/{request_id}/cancel",
    openapi_extra=body_schema(CancelFoodRequest),
    responses={200: {"headers": {"Idempotency-Replayed": REPLAY_HEADER}}},
)
def cancel_food_request(
    request_id: UUID,
    user: CurrentUser,
    key: RequestKey,
    _body: Annotated[CancelFoodRequest, Depends(empty_cancel_body)],
    service: FoodRequests,
    response: Response,
) -> FoodRequestCancelled:
    receipt, replayed = service.cancel(user.id, request_id, key)
    response.headers["Idempotency-Replayed"] = "true" if replayed else "false"
    return receipt

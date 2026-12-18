from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.v1 import showcase_workflow
from app.api.v1.auth import Authentication, AuthRoute, CurrentUser
from app.schemas.home import DonorHome, RecipientHome
from app.services.home import HomeService


class HomeRoute(AuthRoute):
    unavailable_message = "Home summary is unavailable."


router = APIRouter(tags=["home"], route_class=HomeRoute)


def get_home(auth: Authentication, request: Request) -> HomeService:
    return HomeService(auth.database, demo_mode=showcase_workflow(request))


@router.get("/users/me/home")
def home(
    user: CurrentUser, service: Annotated[HomeService, Depends(get_home)]
) -> DonorHome | RecipientHome:
    return service.summary(user.id)

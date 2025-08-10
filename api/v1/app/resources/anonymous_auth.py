

from fastapi import APIRouter


from ..managers.anonymous_user import AnonymousManager


router = APIRouter(prefix="/api/v1/auth", tags=["Anonymous Authentication Flow"])


@router.post(
    "/create",
    summary="Create an anonymous user",
    description="Creates a new anonymous user session, returning a temporary user ID."
)
async def create_anony_user():

    return await AnonymousManager.create_user()


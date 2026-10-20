from api.v1.utils.config import settings
from fastapi import APIRouter, Response, Request
from api.v1.app.user.models.anonymous_user import AnonymousManager, GUEST_COOKIE, GUEST_MAX_AGE

router = APIRouter(prefix="/api/v1/auth", tags=["Anonymous Authentication Flow"])


@router.post("/create")
async def create_anony_user(request: Request, response: Response):
    result, token = await AnonymousManager.create_user()
    response.set_cookie(
        key=GUEST_COOKIE, value=token, max_age=GUEST_MAX_AGE,
        httponly=True, secure=settings.ENVIRONMENT == "production", samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store, private"
    return result

from fastapi import APIRouter


from api.v1.app.anonymous_auth.anonymous_user import AnonymousManager


router = APIRouter(prefix="/api/v1/auth", tags=["Anonymous Authentication Flow"])


@router.post("/create")
async def create_anony_user():
    return await AnonymousManager.create_user()

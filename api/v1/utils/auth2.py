from typing import Optional

from fastapi import HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from starlette.requests import Request
import jwt

from .config import settings
from ...supabase.supabase_client import supabase, service_client
from ..app.models.enums import RoleType


class CustomHTTPBearer(HTTPBearer):
    async def __call__(
            self, request: Request
    ) -> Optional[HTTPAuthorizationCredentials]:
        res = await super().__call__(request)

        try:
            token = jwt.decode(res.credentials, settings.JWT_SECRET, algorithms=[settings.ALGORITHM], audience="authenticated")
            user_id = token["sub"]
            print(f"User ID from CustomBearer {type(user_id)}")
            if not user_id:
                raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User Not Found")
            # user_data_from_db = await database.fetch_one(user.select().where(user.c.id == user_id))
            # response = supabase.table("users").select("*").eq("id", user_id).single().execute()
            user_data_from_db = service_client.table("users").select("*").eq(column="id", value=user_id).single().execute()
            print(f"From CustomBearer {type(user_data_from_db)}")
            request.state.user = user_data_from_db
            return user_data_from_db
        except jwt.InvalidSignatureError:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")
        except jwt.ExpiredSignatureError:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Expired signature")
        except jwt.InvalidTokenError as ex:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=f"{ex}")


oauth2_schema = CustomHTTPBearer()


def is_buyer(request: Request):
    if not request.state.user["role"] == RoleType.buyer:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You are not allowed to perform this operation")


def is_merchant(request: Request):
    if not request.state.user["role"] == RoleType.merchant:
        print(f"From is_merchant {request.json()}")
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You are not allowed to perform this operation")


def is_admin(request: Request):
    if not request.state.user["role"] == RoleType.admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You are not allowed to perform this operation")



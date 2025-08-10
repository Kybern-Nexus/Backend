import jwt
from fastapi import HTTPException, status
from fastapi.security import HTTPBearer
from starlette.requests import Request
from fastapi import Response
from starlette.middleware.base import BaseHTTPMiddleware
from uuid import uuid4
from typing import Optional
import time

from .config import settings
from ..app.models.enums import RoleType
from ..app.models.user_model import User
from ...supabase.supabase_client import service_client

FORBIDDEN_MESSAGE = "You are not allowed to perform this operation"


class CustomHTTPBearer(HTTPBearer):
    async def __call__(self, request: Request) -> User:
        res = await super().__call__(request)
        try:
            token = jwt.decode(
                res.credentials,
                settings.JWT_SECRET,
                algorithms=[settings.ALGORITHM],
                audience="authenticated"
            )
            user_id = token.get("sub")

            if not user_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="User Not Found"
                )

            response = service_client.table("users").select("*").eq("id", user_id).single().execute()
            if not response or not hasattr(response, "data") or not response.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="User not found in database"
                )

            user_data_from_db = response.data

            # Instantiate a User object
            user = User(**user_data_from_db)
            request.state.user = user
            return user

        except jwt.InvalidSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature"
            )
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Expired signature"
            )
        except jwt.InvalidTokenError as ex:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail=f"{ex}"
            )
        except jwt.InvalidKeyError as ex:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail=f"{ex} InvalidKeyError"
            )
        except Exception as ex:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Internal server error {ex}"
            )


oauth2_schema = CustomHTTPBearer()


# Role-based authorization functions
def is_buyer(request: Request):
    user = getattr(request.state, "user", None)
    if not user or user.role not in [RoleType.buyer, RoleType.merchant]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_MESSAGE
        )


def is_merchant(request: Request):
    print(request)
    user = getattr(request.state, "user", None)
    if not user or user.role != RoleType.merchant:
        print(user)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_MESSAGE
        )


def is_admin(request: Request):
    user = getattr(request.state, "user", None)
    if not user or user.role != RoleType.admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_MESSAGE
        )


def is_admin_or_merchant(request: Request):
    user = getattr(request.state, "user", None)
    if not user or user.role not in [RoleType.admin, RoleType.merchant]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_MESSAGE
        )

from ..app.models.order_model import Order

def is_order_owner(request: Request, order_id: str):
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )

    response = service_client.table("orders").select("user_id").eq("id", order_id).single().execute()
    if not response or not hasattr(response, "data") or not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
        )

    order_data = response.data
    if str(user.id) != str(order_data['user_id']):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_MESSAGE
        )
COOKIE_MAX_AGE = 30 * 24 * 60 * 60  # 30 days in seconds


class AnonymousUserMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Check if user is already authenticated
        user = getattr(request.state, "user", None)
        if user and hasattr(user, "id"):
            request.state.user_id = user.id
            print(f"Authenticated user: {request.state.user_id}")
        else:
            # Try to get anonymous ID from cookie
            anonymous_id = request.cookies.get(ANONYMOUS_USER_COOKIE)
        # If no anonymous ID exists, create one
            if not anonymous_id:
                anonymous_id = uuid4()

            # Store anonymous ID in request state
            request.state.anonymous_id = anonymous_id
            print(f"Anonymous user: {anonymous_id}")

        # Process the request
        response = await call_next(request)

        # Ensure anonymous ID is set in cookie for future requests if needed
        if not user and not request.cookies.get(ANONYMOUS_USER_COOKIE):
            response.set_cookie(
                key=ANONYMOUS_USER_COOKIE,
                value=request.state.user_id,
                max_age=COOKIE_MAX_AGE,
                httponly=True,
                samesite="lax"
            )

        return response


def get_user_id(request: Request):
    """
    Get either authenticated user ID or anonymous user ID.
    Returns the appropriate ID to use for the current request.
    """
    return getattr(request.state, "anonymous_id", None)
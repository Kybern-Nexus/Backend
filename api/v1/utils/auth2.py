from fastapi import HTTPException, status, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from starlette.requests import Request
import jwt
from jwt import ImmatureSignatureError,InvalidAudienceError, InvalidAlgorithmError, InvalidIssuedAtError, ExpiredSignatureError
from typing import Optional
from .config import settings
from ...supabase.supabase_client import service_client
from ..app.models.enums import RoleType
from ..app.models.user_model import User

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
            print(f"Here is the error: {ex}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Internal server error {ex}"
            )


oauth2_schema = CustomHTTPBearer()


# Role-based authorization functions
def is_buyer(request: Request):
    user = getattr(request.state, "user", None)
    if not user or user.role != RoleType.buyer:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_MESSAGE
        )

def is_merchant(request: Request):
    user = getattr(request.state, "user", None)
    if not user or user.role != RoleType.merchant:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_MESSAGE
        )

def is_admin(request: Request):
    user = getattr(request.state, "user", None)
    if not user or user.role != RoleType.admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_MESSAGE
        )
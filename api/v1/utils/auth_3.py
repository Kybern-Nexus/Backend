from fastapi import FastAPI, Depends, HTTPException, Request, status
from typing import Optional, Any, Coroutine
from fastapi.security import HTTPBearer
import jwt
from .config import settings
from ...supabase.supabase_client import service_client
from ..app.models.user_model import User


# Custom HTTPBearer for token extraction
class CustomHTTPBearer(HTTPBearer):
    async def __call__(self, request: Request):
        try:
            res = await super().__call__(request)
            print(res.credentials)
            token = jwt.decode(jwt=res.credentials, key=settings.JWT_SECRET,
                algorithms=[settings.JWT_ALGORITHM],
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
        except Exception:
            raise HTTPException(detail="he ffuc", status_code=status.HTTP_404_NOT_FOUND)
oauth2_scheme = CustomHTTPBearer()

# Dependency to allow optional authentication
async def get_current_user(auth: Optional[dict] = Depends(oauth2_scheme)) -> Optional[dict]:
    print(auth)
    return auth  # Returns the decoded token if authenticated, or None if anonymous


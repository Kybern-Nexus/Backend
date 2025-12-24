import jwt
from fastapi import HTTPException, status, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import RoleType
from dotenv import load_dotenv
import os

load_dotenv()
SECRET_KEY = os.environ.get("SECRET_KEY")
ALGORITHM = "HS256"

FORBIDDEN_MESSAGE = "You are not allowed to perform this operation"


class CustomHTTPBearer(HTTPBearer):
    """Custom JWT authentication for all users."""

    async def __call__(self, request: Request) -> User:
        credentials: HTTPAuthorizationCredentials = await super().__call__(request)
        token = credentials.credentials

        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            user_id: str = payload.get("sub")
            if not user_id:
                raise HTTPException(status_code=401, detail="Invalid token")
        except jwt.ExpiredSignatureError:
            raise HTTPException(status_code=401, detail="Token expired")
        except jwt.InvalidTokenError:
            raise HTTPException(status_code=401, detail="Invalid token")

        # Fetch user from SQL DB
        db: Session = getattr(request.state, "db", None)
        local_db_session = False
        
        if not db:
            # Create a new session if not provided by middleware
            from api.v1.database.db import SessionLocal
            db = SessionLocal()
            local_db_session = True

        try:
            user = db.query(User).filter(User.id == user_id).first()
            if not user:
                raise HTTPException(status_code=404, detail="User not found")

            # Attach user to request state
            request.state.user = user
            return user
        finally:
            if local_db_session:
                db.close()


# Dependency for endpoints
oauth2_schema = CustomHTTPBearer()

# Role-based access
def is_buyer(request: Request):
    user = getattr(request.state, "user", None)
    if not user or user.role != RoleType.BUYER:
        raise HTTPException(status_code=403, detail=FORBIDDEN_MESSAGE)


def is_merchant(request: Request):
    user = getattr(request.state, "user", None)
    if not user or user.role != RoleType.MERCHANT:
        raise HTTPException(status_code=403, detail=FORBIDDEN_MESSAGE)


def is_admin(request: Request):
    user = getattr(request.state, "user", None)
    if not user or user.role != RoleType.ADMIN:
        raise HTTPException(status_code=403, detail=FORBIDDEN_MESSAGE)


def is_admin_or_merchant(request: Request):
    user = getattr(request.state, "user", None)
    if not user or user.role not in [RoleType.ADMIN, RoleType.MERCHANT]:
        raise HTTPException(status_code=403, detail=FORBIDDEN_MESSAGE)

def get_user_id(request: Request): 
    """ Get either authenticated user ID or anonymous user ID. 
    Returns the appropriate ID to use for the current request. 
    """ 
    return getattr(request.state, "anonymous_id", None)
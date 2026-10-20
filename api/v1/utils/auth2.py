import jwt
from fastapi import HTTPException, status, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import RoleType
from dotenv import load_dotenv
import os
from api.v1.app.admin.models.admin_model import User as AdminUser
from api.v1.app.admin.models.enums import AdminType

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
            # Check user role from payload to decide which table to query
            role = payload.get("role")
            
            if role in ["admin", "supper"]:
                user = db.query(AdminUser).filter(AdminUser.id == user_id).first()
            else:
                user = db.query(User).filter(User.id == user_id).first()

            if not user:
                raise HTTPException(status_code=404, detail="User not found")

            # Attach user to request state
            request.state.user = user

            # Check if user is active
            if not user.is_active:
                raise HTTPException(status_code=403, detail="Your account has been suspended. Please contact support.")

            return user
        finally:
            if local_db_session:
                db.close()


# Dependency for endpoints
oauth2_schema = CustomHTTPBearer()

# Role-based access
def is_buyer(user: User):
    if not user or user.role != RoleType.BUYER:
        raise HTTPException(status_code=403, detail=FORBIDDEN_MESSAGE)


def is_merchant(user: User):
    if not user or user.role != RoleType.MERCHANT:
        raise HTTPException(status_code=403, detail=FORBIDDEN_MESSAGE)


def is_admin(user: User | AdminUser):
    # Check if it's an admin user
    if user and hasattr(user, 'role') and isinstance(user.role, AdminType):
        return
        
    if not user or user.role != RoleType.ADMIN:
        raise HTTPException(status_code=403, detail=FORBIDDEN_MESSAGE)


def is_admin_or_merchant(user: User | AdminUser):
    # Allow if admin
    if user and hasattr(user, 'role') and isinstance(user.role, AdminType):
        return

    if not user or user.role not in [RoleType.ADMIN, RoleType.MERCHANT]:
        raise HTTPException(status_code=403, detail=FORBIDDEN_MESSAGE)

async def get_cart_user_id(request: Request):
    """Resolve an authenticated user or a database-validated guest session."""
    if request.headers.get("Authorization"):
        user = await oauth2_schema(request)
        return user.id
    from api.v1.app.user.models.anonymous_user import AnonymousManager, GUEST_COOKIE
    return AnonymousManager.get_user_id(request.cookies.get(GUEST_COOKIE))

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.v1.app.user.models.user_model import User
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt, os
from api.v1.app.enums.enums import RoleType

SECRET_KEY = os.environ.get("SECRET_KEY")
ALGORITHM = "HS256"
FORBIDDEN_MESSAGE = "You are not allowed to perform this operation"

bearer_scheme = HTTPBearer()

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db)
):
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

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    return user

def require_role(required_role: RoleType):
    async def role_checker(user: User = Depends(get_current_user)):
        if user.role != required_role:
            raise HTTPException(status_code=403, detail=FORBIDDEN_MESSAGE)
        return user
    return role_checker

def require_roles(*allowed_roles: RoleType):
    async def roles_checker(user: User = Depends(get_current_user)):
        if user.role not in allowed_roles:
            raise HTTPException(status_code=403, detail=FORBIDDEN_MESSAGE)
        return user
    return roles_checker
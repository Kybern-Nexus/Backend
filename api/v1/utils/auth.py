"""All browser authorization resolves current database-backed cookie sessions."""

from fastapi import Depends, HTTPException
from api.infrastructure.identity.http import current_user as get_current_user
from api.v1.app.enums.enums import RoleType

FORBIDDEN_MESSAGE = "You are not allowed to perform this operation"


def require_role(required_role: RoleType):
    return require_roles(required_role)


def require_roles(*allowed_roles: RoleType):
    async def check(user=Depends(get_current_user)):
        if user.role not in allowed_roles:
            raise HTTPException(403, FORBIDDEN_MESSAGE)
        return user

    return check

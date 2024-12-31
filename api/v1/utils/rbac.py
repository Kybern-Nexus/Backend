from fastapi import HTTPException, Depends, status
from .auth import get_current_user, User
from typing import List, Callable

def has_role(required_roles: List[str]) -> Callable[[User], User]:
    """
    Validates that the current user has one of the required roles.
    """
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in required_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"User role '{current_user.role}' is not authorized to perform this action. "
                       f"Allowed roles: {required_roles}",
            )
        return current_user
    return role_checker

def is_merchant(current_user: User = Depends(get_current_user)) -> User:
    """
    Ensures the current user has the 'merchant' role.
    """
    return has_role(['merchant'])(current_user)


def is_admin(current_user: User = Depends(get_current_user)) -> User:
    """
    Ensures the current user has the 'admin' role.
    """
    return has_role(['admin'])(current_user)
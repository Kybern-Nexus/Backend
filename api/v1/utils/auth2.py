"""Compatibility names for one authoritative cookie authentication dependency."""

from fastapi import Request, Depends, HTTPException
from sqlalchemy.orm import Session
from api.v1.app.user.models.user_model import User  # noqa: F401 - compatibility import
from api.v1.app.enums.enums import RoleType
from api.v1.database.db import get_db
from api.infrastructure.identity.http import current_user, check_csrf
from api.infrastructure.identity.sessions import cookie_names
from api.v1.utils.config import settings

oauth2_schema = current_user


def principal(value):
    return (
        getattr(getattr(value, "state", None), "user", None)
        if isinstance(value, Request)
        else value
    )


def is_buyer(value):
    if getattr(principal(value), "role", None) != RoleType.BUYER:
        raise HTTPException(403, "Buyer access required")


def is_merchant(value):
    if getattr(principal(value), "role", None) != RoleType.MERCHANT:
        raise HTTPException(403, "Merchant access required")


def is_admin(value):
    raise HTTPException(403, "Privileged workspace is unavailable")


def is_admin_or_merchant(value):
    is_merchant(value)


async def get_cart_user_id(request: Request, db: Session = Depends(get_db)):
    if request.cookies.get(cookie_names(settings)["access"]) or request.cookies.get(
        cookie_names(settings)["refresh"]
    ):
        return (await current_user(request, db)).id
    from api.v1.app.user.models.anonymous_user import AnonymousManager, GUEST_COOKIE

    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_csrf(request, db)
    return AnonymousManager.get_user_id(request.cookies.get(GUEST_COOKIE))

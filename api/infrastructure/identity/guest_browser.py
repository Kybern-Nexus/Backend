"""Idempotent browser guest creation; no silent cookie replacement or cart loss."""

import hashlib
import hmac
from datetime import timedelta
from uuid import uuid4
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from redis.exceptions import RedisError
from api.v1.utils.config import settings
from api.v1.app.user.models.anonymous_user import (
    AnonymousSession,
    GUEST_COOKIE,
    GUEST_MAX_AGE,
)
from api.infrastructure.clients import create_redis_client
from .sessions import cookie_names, digest, utcnow
from .http import PRIVATE, check_csrf
from . import csrf

CREATE_LIMIT = """
local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],60) end
if n>tonumber(ARGV[1]) then return math.max(redis.call('TTL',KEYS[1]),1) end
return 0
"""


def authenticated_cookies(request):
    """Account credentials present (historical name retained for guest callers)."""
    from .transport import account_credentials

    return account_credentials(request, settings)


def active_guest(db, token, *, read=False):
    guest = (
        db.scalar(
            select(AnonymousSession)
            .where(AnonymousSession.token_hash == digest(token))
            .with_for_update(read=read)
            .execution_options(populate_existing=True)
        )
        if token
        else None
    )
    return (
        guest
        if guest and not guest.linked_user_id and guest.expires_at > utcnow()
        else None
    )


def unavailable():
    return HTTPException(
        409,
        {
            "code": "guest_session_unavailable",
            "message": "Your guest session is no longer available. Explicitly start a new guest session from your cart or conversations before continuing or signing in.",
        },
        headers=PRIVATE,
    )


async def creation_budget(request):

    peer = request.client.host if request.client else "unknown"
    opaque = hmac.new(
        settings.SECRET_KEY.get_secret_value().encode(), peer.encode(), hashlib.sha256
    ).hexdigest()
    try:
        # Only new sessions need Redis; close this rare-use connection in its
        # owning event loop rather than borrowing a module-global async client.
        async with create_redis_client(settings) as redis:
            wait = await redis.eval(
                CREATE_LIMIT,
                1,
                "guest-create:ip:" + opaque,
                settings.GUEST_SESSION_CREATE_PER_MINUTE,
            )
    except RedisError:
        raise HTTPException(
            503, "Guest sessions are temporarily unavailable", headers=PRIVATE
        ) from None
    if wait:
        raise HTTPException(
            429,
            "Please wait before starting another guest session",
            headers={**PRIVATE, "Retry-After": str(wait)},
        )


def prepare_guest(request, db):
    check_csrf(request, db)
    if authenticated_cookies(request):
        raise HTTPException(409, "Use your signed-in account cart", headers=PRIVATE)
    supplied = request.cookies.get(GUEST_COOKIE)
    if supplied:
        guest = active_guest(db, supplied)
        if not guest:
            raise unavailable()
        return guest, None
    # Matching signed challenges produce one secret across initialization retries.
    challenge = request.cookies.get(cookie_names(settings)["preauth"])
    csrf.preauth_csrf(challenge, settings)
    token = hmac.new(
        settings.SECRET_KEY.get_secret_value().encode(),
        ("martsplaza-guest:v1:" + challenge).encode(),
        hashlib.sha256,
    ).hexdigest()
    guest = active_guest(db, token)
    if not guest and db.scalar(
        select(AnonymousSession.id).where(AnonymousSession.token_hash == digest(token))
    ):
        raise unavailable()  # Never reissue a consumed challenge's credential.
    return guest, token


def insert_guest(db, token):
    db.execute(
        insert(AnonymousSession)
        .values(
            id=uuid4(),
            token_hash=digest(token),
            expires_at=utcnow() + timedelta(seconds=GUEST_MAX_AGE),
        )
        .on_conflict_do_nothing(index_elements=["token_hash"])
    )
    guest = active_guest(db, token)
    if not guest:
        raise unavailable()
    return guest


async def ensure(request, response, db):
    # Sequential worker calls keep synchronous PostgreSQL work off the event
    # loop. This request never uses its session from two threads concurrently.
    guest, token = await run_in_threadpool(prepare_guest, request, db)
    if guest is None:
        await creation_budget(request)
        guest = await run_in_threadpool(insert_guest, db, token)
    if token is not None:
        response.set_cookie(
            GUEST_COOKIE,
            token,
            max_age=max(1, int((guest.expires_at - utcnow()).total_seconds())),
            path="/",
            httponly=True,
            secure=settings.ENVIRONMENT == "production",
            samesite="lax",
        )
    return guest


def reset(request, response, db):
    check_csrf(request, db)
    if authenticated_cookies(request):
        raise HTTPException(409, "Use your signed-in account cart", headers=PRIVATE)
    if active_guest(db, request.cookies.get(GUEST_COOKIE)):
        raise HTTPException(
            409,
            "Your guest cart is still active. Remove selections individually.",
            headers=PRIVATE,
        )
    # Explicit recovery changes browser credentials only. It never deletes a
    # claimed account's cart or another anonymous cart's durable records.
    response.delete_cookie(
        GUEST_COOKIE,
        path="/",
        httponly=True,
        secure=settings.ENVIRONMENT == "production",
        samesite="lax",
    )
    csrf.bootstrap(db, {}, response, settings)
    response.headers.update(PRIVATE)
    return {"message": "You can now start a new guest cart."}

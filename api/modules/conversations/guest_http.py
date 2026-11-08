"""Guest cookies confer conversation ownership only, never account/checkout access."""

import hashlib
import hmac
from types import SimpleNamespace
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from redis.exceptions import RedisError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from api.infrastructure.clients import create_redis_client
from api.infrastructure.identity.guest_browser import (
    active_guest,
    authenticated_cookies,
    unavailable,
)
from api.infrastructure.identity.http import PRIVATE, check_csrf, current_user
from api.v1.app.enums.enums import RoleType
from api.v1.app.user.models.anonymous_user import GUEST_COOKIE
from api.v1.database.db import get_db
from api.v1.utils.config import settings

from .participants import ensure_guest

RATE = """
local a=redis.call('INCR',KEYS[1]); if a==1 then redis.call('EXPIRE',KEYS[1],60) end
local b=redis.call('INCR',KEYS[2]); if b==1 then redis.call('EXPIRE',KEYS[2],60) end
if a>tonumber(ARGV[1]) or b>tonumber(ARGV[2]) then return math.max(redis.call('TTL',KEYS[1]),redis.call('TTL',KEYS[2]),1) end
return 0
"""


async def conversation_user(request: Request, db: Annotated[Session, Depends(get_db)]):
    if authenticated_cookies(request):
        return await current_user(
            request, db
        )  # Invalid account cookies never downgrade to guest.
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_csrf(request, db)
    readonly = request.method in {"GET", "HEAD", "OPTIONS"}
    guest = await run_in_threadpool(
        active_guest, db, request.cookies.get(GUEST_COOKIE), read=readonly
    )
    if not guest:
        raise unavailable()
    if not readonly:
        await run_in_threadpool(ensure_guest, db, guest)
    else:

        def check_kind():
            from .models import ConversationParticipant

            row = db.get(ConversationParticipant, guest.id)
            if row and (row.guest_id != guest.id or row.user_id is not None):
                raise unavailable()

        await run_in_threadpool(check_kind)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        peer = request.client.host if request.client else "unknown"

        def opaque(value):
            return hmac.new(
                settings.SECRET_KEY.get_secret_value().encode(),
                value.encode(),
                hashlib.sha256,
            ).hexdigest()

        try:
            async with create_redis_client(settings) as redis:
                wait = await redis.eval(
                    RATE,
                    2,
                    "guest-conversation:{martsplaza}:guest:" + opaque(str(guest.id)),
                    "guest-conversation:{martsplaza}:peer:" + opaque(peer),
                    settings.GUEST_CONVERSATION_WRITE_PER_MINUTE,
                    settings.GUEST_CONVERSATION_IP_PER_MINUTE,
                )
        except RedisError:
            raise HTTPException(
                503, "Guest conversations are temporarily unavailable", headers=PRIVATE
            ) from None
        if wait:
            raise HTTPException(
                429,
                "Please wait before sending another request",
                headers={**PRIVATE, "Retry-After": str(wait)},
            )
    from api.infrastructure.jobs.models import utcnow

    if guest.expires_at <= utcnow():
        raise unavailable()
    principal = SimpleNamespace(id=guest.id, role=RoleType.BUYER, is_guest=True)
    request.state.user = principal
    return principal

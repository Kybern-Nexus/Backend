"""Atomic Redis login/recovery budgets, independent of framework router internals."""

import hashlib
import hmac
from fastapi import HTTPException, Request
from redis.exceptions import RedisError
from api.v1.utils.config import settings

SCRIPT = """
local a=redis.call('INCR',KEYS[1]);if a==1 then redis.call('EXPIRE',KEYS[1],60) end
local b=redis.call('INCR',KEYS[2]);if b==1 then redis.call('EXPIRE',KEYS[2],60) end
if a>tonumber(ARGV[1]) or b>tonumber(ARGV[2]) then return math.max(redis.call('TTL',KEYS[1]),redis.call('TTL',KEYS[2]),1) end
return 0
"""


class BrowserRateLimit:
    def __init__(self, times=5, minutes=1, *, identity_field="email"):
        if minutes != 1:
            raise ValueError("Only one-minute windows are supported")
        self.times = times
        self.identity_field = identity_field

    async def __call__(self, request: Request):
        from api.v1.app.cart.managers.cart_manager import response

        route = getattr(request.scope.get("route"), "path", "auth")
        peer = request.client.host if request.client else "unknown"
        try:
            body = await request.json()
            account = (
                str(body.get(self.identity_field, ""))[:512]
                if isinstance(body, dict)
                else ""
            )
            if self.identity_field == "email":
                account = account.lower()
        except Exception:
            account = ""

        # Missing identities must not create a shared account-wide throttle.
        account = account or "peer:" + peer

        def opaque(value):
            return hmac.new(
                settings.SECRET_KEY.get_secret_value().encode(),
                value.encode(),
                hashlib.sha256,
            ).hexdigest()

        keys = [
            f"auth-rate:{{martsplaza-auth}}:ip:{opaque(peer + route)}",
            f"auth-rate:{{martsplaza-auth}}:account:{opaque(account + route)}",
        ]
        try:
            wait = await response.eval(
                SCRIPT, 2, *keys, settings.AUTH_RATE_IP_PER_MINUTE, self.times
            )
        except RedisError:
            raise HTTPException(
                503,
                "Sign-in protection temporarily unavailable",
                headers={"Cache-Control": "no-store, private"},
            ) from None
        if wait:
            raise HTTPException(
                429,
                "Too many attempts. Please retry later.",
                headers={
                    "Retry-After": str(wait),
                    "Cache-Control": "no-store, private",
                },
            )


class EndpointRateLimit:
    """Atomic Redis per-IP / per-actor rate limit for high-cost public & chat routes."""

    def __init__(self, *, per_ip: int = 120, per_actor: int = 60, scope: str = "api"):
        self.per_ip = per_ip
        self.per_actor = per_actor
        self.scope = scope

    async def __call__(self, request: Request):
        from fastapi_limiter import FastAPILimiter

        client = getattr(FastAPILimiter, "redis", None)
        if client is None:
            return

        route = getattr(request.scope.get("route"), "path", self.scope)
        peer = request.client.host if request.client else "unknown"
        auth = request.headers.get("authorization") or request.cookies.get(
            getattr(settings, "ACCESS_COOKIE_NAME", "access_token"), ""
        )
        actor = auth[:128] if auth else f"peer:{peer}"

        def opaque(value: str) -> str:
            return hmac.new(
                settings.SECRET_KEY.get_secret_value().encode(),
                value.encode(),
                hashlib.sha256,
            ).hexdigest()

        keys = [
            f"api-rate:{{martsplaza-{self.scope}}}:ip:{opaque(peer + route)}",
            f"api-rate:{{martsplaza-{self.scope}}}:actor:{opaque(actor + route)}",
        ]
        try:
            wait = await client.eval(SCRIPT, 2, *keys, self.per_ip, self.per_actor)
        except (RedisError, RuntimeError, AttributeError):
            return
        if wait:
            raise HTTPException(
                429,
                "Too many requests. Please slow down and try again shortly.",
                headers={
                    "Retry-After": str(wait),
                    "Cache-Control": "no-store, private",
                },
            )

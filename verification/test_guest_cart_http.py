"""Real guest cookies, cart carryover, recovery and concurrent initialization."""

# ruff: noqa: F401, F811
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4
from unittest.mock import AsyncMock
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from redis.exceptions import RedisError
from redis.asyncio import Redis
from api.infrastructure.identity.limiting import BrowserRateLimit
from verification.test_marketplace_cart import (
    buyer_cart,
    chat,
    catalog,
    identity,
    work,
    body,
)
from api.modules.commerce import http, service
from api.modules.commerce.models import Cart
from api.infrastructure.identity import sessions, guest_browser
from api.infrastructure.identity.http import router as auth_router
from api.infrastructure.identity.boundary import BrowserBoundary
from api.infrastructure.identity.models import IdentityCart
from api.v1.app.user.resources.anonymous_auth import router as anonymous_router
from api.v1.app.user.models.anonymous_user import AnonymousSession, GUEST_COOKIE
from api.v1.app.user.models.user_model import User
from api.v1.database import db as database
from api.v1.utils.config import settings
from api.v1.utils.passwords import pwd_context
from api.infrastructure.jobs.models import utcnow

pytestmark = pytest.mark.integration
PATH = "/api/v1/commerce/cart"


@pytest.fixture
def guest_http(buyer_cart):
    chat, _ = buyer_cart
    app = FastAPI()
    for router in (http.router, auth_router, anonymous_router):
        app.include_router(router)
    app.add_middleware(BrowserBoundary)
    # Password rate limiting has independent coverage. Guest creation budgets
    # below remain real; avoid sharing the legacy login client's event loop.
    for route in auth_router.routes:
        for dependency in getattr(route, "dependencies", []):
            if isinstance(dependency.dependency, BrowserRateLimit):
                app.dependency_overrides[dependency.dependency] = lambda: None

    def db_session():
        with chat[0]() as db:
            yield db

    app.dependency_overrides[database.get_db] = db_session
    tokens = set()
    with ExitStack() as stack:

        def client(peer=None):
            return stack.enter_context(
                TestClient(
                    app,
                    headers={"Origin": settings.CORS_ORIGINS[0]},
                    client=(peer or uuid4().hex, 50000),
                )
            )

        def post(c, path, json=None):
            csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
            result = c.post(path, json=json or {}, headers={"X-CSRF-Token": csrf})
            if c.cookies.get(GUEST_COOKIE):
                tokens.add(c.cookies[GUEST_COOKIE])
            return result

        yield {"chat": chat, "client": client, "post": post}
    with chat[0].begin() as db:
        ids = select(AnonymousSession.id).where(
            AnonymousSession.token_hash.in_([sessions.digest(t) for t in tokens])
        )
        db.execute(delete(Cart).where(Cart.owner_id.in_(ids)))
        db.execute(delete(IdentityCart).where(IdentityCart.owner_id.in_(ids)))
        db.execute(delete(AnonymousSession).where(AnonymousSession.id.in_(ids)))


def put(b, c, quantity="1"):
    value = body(b["chat"], quantity=quantity).model_dump(mode="json")
    csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = c.put(PATH + "/items", json=value, headers={"X-CSRF-Token": csrf})
    assert response.status_code == 200
    return response.json()


def test_guest_reuse_refresh_failure_and_legacy_entry_preserve_cart(guest_http):
    b = guest_http
    c = b["client"]()
    assert c.post(PATH + "/session").status_code == 403
    created = b["post"](c, PATH + "/session")
    assert created.status_code == 200 and created.json()["is_guest"]
    token = c.cookies[GUEST_COOKIE]
    assert token not in created.text
    assert (
        "HttpOnly" in created.headers["set-cookie"]
        and "SameSite=lax" in created.headers["set-cookie"]
    )
    cart = put(b, c, "1.5")
    denied_refresh = b["post"](c, "/api/v1/auth/refresh")
    assert denied_refresh.status_code == 401
    assert "set-cookie" not in denied_refresh.headers
    assert c.cookies[GUEST_COOKIE] == token
    again = b["post"](c, PATH + "/session")
    assert again.json()["stores"] == cart["stores"]
    legacy = b["post"](c, "/api/v1/auth/create")
    assert legacy.status_code == 200 and c.cookies[GUEST_COOKIE] == token
    assert "no-store" in again.headers["cache-control"]
    with b["chat"][0]() as db:
        row = db.scalar(
            select(AnonymousSession).where(
                AnonymousSession.token_hash == sessions.digest(token)
            )
        )
        assert str(row.id) == legacy.json()["user"]["id"]
        assert row.token_hash != token
    assert b["post"](c, PATH + "/session/reset").status_code == 409
    assert c.cookies[GUEST_COOKIE] == token


def test_parallel_initializers_share_one_cookie_and_guest_row(guest_http):
    b = guest_http
    first, second = b["client"](), b["client"]()
    first.get("/api/v1/auth/csrf")
    second.cookies.update(first.cookies)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda c: b["post"](c, PATH + "/session"), (first, second))
        )
    assert all(r.status_code == 200 for r in results)
    assert first.cookies[GUEST_COOKIE] == second.cookies[GUEST_COOKIE]
    with b["chat"][0]() as db:
        assert (
            db.query(AnonymousSession)
            .filter_by(token_hash=sessions.digest(first.cookies[GUEST_COOKIE]))
            .count()
            == 1
        )


def test_expired_guest_requires_explicit_recovery_and_retains_old_data(guest_http):
    b = guest_http
    c = b["client"]()
    b["post"](c, PATH + "/session")
    token = c.cookies[GUEST_COOKIE]
    put(b, c)
    with b["chat"][0].begin() as db:
        guest = db.scalar(
            select(AnonymousSession).where(
                AnonymousSession.token_hash == sessions.digest(token)
            )
        )
        guest.expires_at = utcnow() - timedelta(seconds=1)
        old_id = guest.id
    denied = b["post"](c, PATH + "/session")
    assert (
        denied.status_code == 409
        and denied.json()["detail"]["code"] == "guest_session_unavailable"
    )
    assert c.cookies[GUEST_COOKIE] == token
    assert c.post(PATH + "/session/reset").status_code == 403
    assert b["post"](c, PATH + "/session/reset").status_code == 200
    assert GUEST_COOKIE not in c.cookies
    fresh = b["post"](c, PATH + "/session")
    assert fresh.status_code == 200 and fresh.json()["stores"] == []
    assert c.cookies[GUEST_COOKIE] != token
    with b["chat"][0]() as db:
        assert len(db.get(Cart, old_id).items) == 1


def test_guest_cart_merges_on_real_password_login_and_old_cookie_cannot_replay(
    guest_http,
):
    b = guest_http
    chat = b["chat"]
    c = b["client"]()
    b["post"](c, PATH + "/session")
    token = c.cookies[GUEST_COOKIE]
    put(b, c, "1.5")
    with chat[0].begin() as db:
        user = db.get(User, chat[2])
        user.email = f"guest-cart-{uuid4().hex}@example.com"
        email = user.email
        user.hashed_password = pwd_context.hash("SyntheticGuestPassword!123")
        service.put_item(db, chat[2], body(chat, quantity="2"))
    signed = b["post"](
        c,
        "/api/v1/auth/login",
        {"email": email, "password": "SyntheticGuestPassword!123"},
    )
    assert signed.status_code == 200 and GUEST_COOKIE not in c.cookies
    cart = b["post"](c, PATH + "/session")
    assert not cart.json()["is_guest"]
    assert cart.json()["stores"][0]["items"][0]["quantity"] == "3.5"
    assert b["post"](c, PATH + "/session/reset").status_code == 409
    other = b["client"]()
    other.cookies.set(GUEST_COOKIE, token)
    denied = b["post"](other, PATH + "/session")
    assert (
        denied.status_code == 409
        and denied.json()["detail"]["code"] == "guest_session_unavailable"
    )
    other.cookies.delete(GUEST_COOKIE)
    # Reusing the original signed preauth challenge cannot reissue a claimed token.
    names = sessions.cookie_names(settings)
    other.cookies.set(
        names["preauth"],
        c.cookies[names["preauth"]],
        domain="testserver.local",
        path="/",
    )
    assert b["post"](other, PATH + "/session").status_code == 409


def test_stale_account_cookie_never_falls_back_to_guest(guest_http):
    b = guest_http
    c = b["client"]()
    b["post"](c, PATH + "/session")
    token = c.cookies[GUEST_COOKIE]
    cart = put(b, c, "1.5")
    c.cookies.set(
        sessions.cookie_names(settings)["access"],
        "invalid",
        domain="testserver.local",
        path="/",
    )
    result = b["post"](c, PATH + "/session")
    assert result.status_code == 401
    assert "set-cookie" not in result.headers
    assert c.cookies[GUEST_COOKIE] == token

    denied_refresh = b["post"](c, "/api/v1/auth/refresh")
    assert denied_refresh.status_code == 401
    assert sessions.cookie_names(settings)["access"] not in c.cookies
    assert c.cookies[GUEST_COOKIE] == token
    assert b["post"](c, PATH + "/session").json()["stores"] == cart["stores"]


def test_guest_creation_budget_and_redis_failure_do_not_break_valid_guest(
    guest_http, monkeypatch
):

    b = guest_http
    monkeypatch.setattr(settings, "GUEST_SESSION_CREATE_PER_MINUTE", 1)
    peer = uuid4().hex
    first, second = b["client"](peer), b["client"](peer)
    assert b["post"](first, PATH + "/session").status_code == 200
    limited = b["post"](second, PATH + "/session")
    assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0
    assert GUEST_COOKIE not in second.cookies
    monkeypatch.setattr(
        Redis, "eval", AsyncMock(side_effect=RedisError("synthetic outage"))
    )
    assert b["post"](first, PATH + "/session").status_code == 200
    unavailable = b["post"](b["client"](), PATH + "/session")
    assert unavailable.status_code == 503

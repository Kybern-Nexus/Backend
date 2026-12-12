"""Native transport exercises real identity services/DB without provider calls."""

import asyncio
import json
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, update
from starlette.requests import Request

from verification.test_identity_http import browser, PASSWORD  # noqa: F401
from verification.test_browser_sessions import identity  # noqa: F401
from verification.test_durable_jobs import work  # noqa: F401
from api.infrastructure.identity import sessions
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.modules.mobile_auth import http as mobile
from api.modules.mobile_auth.models import MobileSession
from api.modules.commerce import http as cart, orders_http
from api.modules.conversations import http as conversations
from api.v1.app.enums.enums import RoleType
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
from api.v1.utils.passwords import pwd_context

pytestmark = pytest.mark.integration
PREFIX = "/api/v1/mobile/auth"


@pytest.fixture
def native(browser):  # noqa: F811 - imported shared pytest fixture
    app = browser["app"]
    for router in (
        mobile.router,
        cart.router,
        orders_http.router,
        conversations.router,
    ):
        app.include_router(router)
        for route in router.routes:
            for dependency in getattr(route, "dependencies", []):
                if isinstance(dependency.dependency, BrowserRateLimit):
                    app.dependency_overrides[dependency.dependency] = lambda: None
    return browser


def sign_in(n, password=PASSWORD):
    result = n["client"].post(
        PREFIX + "/login",
        json={
            "email": n["email"],
            "password": password,
            "platform": "android",
            "device_id": "synthetic-device",
        },
    )
    assert result.status_code == 200, result.text
    assert "set-cookie" not in result.headers
    return result.json()


def bearer(pair):
    return {"Authorization": "Bearer " + pair["access_token"]}


def test_native_password_preserves_spaces_and_cart_uses_account(native):
    password = " " + PASSWORD + " "
    with native["factory"].begin() as db:
        db.get(User, native["id"]).hashed_password = pwd_context.hash(password)
    pair = sign_in(native, password)
    result = native["client"].get("/api/v1/commerce/cart", headers=bearer(pair))
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "no-store, private"
    assert (
        native["client"].get(PREFIX + "/session", headers=bearer(pair)).status_code
        == 200
    )


def test_native_financial_write_authenticates_before_csrf_exemption(
    native, monkeypatch
):
    pair = sign_in(native)
    seen = []

    def submit(db, user_id, review_id, body):
        seen.append(user_id)
        return {"submitted": True}

    monkeypatch.setattr(orders_http.orders, "submit", submit)
    path = f"/api/v1/commerce/cart/checkouts/{uuid4()}/submit"
    data = {"client_id": str(uuid4())}
    result = native["client"].post(path, json=data, headers=bearer(pair))
    assert result.status_code == 201, result.text
    assert seen == [native["id"]]
    assert (
        native["client"]
        .post(path, json=data, headers={"Authorization": "Bearer invalid"})
        .status_code
        == 401
    )
    # An ambient browser cookie must not be exempted by adding a Bearer header.
    native["client"].cookies.set("untrusted-cookie", "synthetic")
    assert (
        native["client"].post(path, json=data, headers=bearer(pair)).status_code == 403
    )
    assert seen == [native["id"]]


def test_mobile_registration_links_use_current_one_use_recovery(native):
    email = str(uuid4()) + "@example.com"
    response = native["client"].post(
        PREFIX + "/register",
        json={
            "email": email,
            "password": PASSWORD,
            "first_name": "Native",
            "last_name": "Test",
        },
    )
    assert response.status_code == 201, response.text
    with native["factory"]() as db:
        user = db.scalar(select(User).where(User.email == email))
        native["users"].add(user.id)
    _, token, purpose = native["mail"][-1]
    assert purpose == "verify"
    # Link can be consumed by the existing browser endpoint, not only native.
    from verification.test_identity_http import post

    assert (
        post(
            native["client"], "/api/v1/auth/verify_email", {"token": token}
        ).status_code
        == 200
    )
    native["client"].cookies.clear()
    assert (
        native["client"]
        .post(PREFIX + "/verify-email", json={"token": token})
        .status_code
        == 400
    )
    assert (
        native["client"].post(PREFIX + "/register", json={"email": email}).status_code
        == 422
    )


def test_native_recovery_reset_payload_revokes_old_tokens_and_is_one_use(native):
    pair = sign_in(native)
    response = native["client"].post(
        PREFIX + "/forgot-password", json={"email": native["email"]}
    )
    assert response.status_code == 200, response.text
    _, token, purpose = native["mail"][-1]
    assert purpose == "reset"
    path = PREFIX + "/reset-password"
    assert (
        native["client"]
        .post(path, json={"token": token, "hashed_password": "weakword"})
        .status_code
        == 422
    )
    assert (
        native["client"]
        .post(
            path,
            json={
                "token": token,
                "hashed_password": PASSWORD,
                "confirm_password": "different",
            },
        )
        .status_code
        == 422
    )
    data = {"token": token, "hashed_password": "NewNativePassword!123"}
    assert native["client"].post(path, json=data).status_code == 200
    assert native["client"].post(path, json=data).status_code == 400
    assert (
        native["client"].get(PREFIX + "/session", headers=bearer(pair)).status_code
        == 401
    )
    assert (
        native["client"]
        .post(PREFIX + "/refresh", json={"refresh_token": pair["refresh_token"]})
        .status_code
        == 401
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"hashed_password": "synthetic-new-hash"},
        {"role": RoleType.MERCHANT},
        {"is_active": False},
        {"email_verified": False},
        {"deleted_at": sessions.utcnow()},
    ],
)
def test_database_security_trigger_revokes_mobile_sessions(native, changes):
    pair = sign_in(native)
    with native["factory"].begin() as db:
        # Direct SQL must work without the ORM helper.
        db.execute(update(User).where(User.id == native["id"]).values(**changes))
        assert all(
            s.revoked_at is not None
            for s in db.scalars(
                select(MobileSession).where(MobileSession.user_id == native["id"])
            )
        )
    assert (
        native["client"].get(PREFIX + "/session", headers=bearer(pair)).status_code
        == 401
    )
    assert (
        native["client"]
        .post(PREFIX + "/refresh", json={"refresh_token": pair["refresh_token"]})
        .status_code
        == 401
    )


def test_native_refresh_replay_revokes_successor(native):
    first = sign_in(native)
    result = native["client"].post(
        PREFIX + "/refresh", json={"refresh_token": first["refresh_token"]}
    )
    assert result.status_code == 200, result.text
    second = result.json()
    assert first["refresh_token"] != second["refresh_token"]
    assert (
        native["client"]
        .post(PREFIX + "/refresh", json={"refresh_token": first["refresh_token"]})
        .status_code
        == 401
    )
    assert (
        native["client"].get(PREFIX + "/session", headers=bearer(second)).status_code
        == 401
    )


def test_native_role_upgrade_reissues_native_credentials_without_browser_cookies(
    native,
):
    first = sign_in(native)
    result = native["client"].post("/api/v1/auth/role/upgrade", headers=bearer(first))
    assert result.status_code == 200, result.text
    assert "set-cookie" not in result.headers
    assert result.json()["user_data"]["role"] == RoleType.MERCHANT.value
    assert (
        native["client"]
        .get(PREFIX + "/session", headers=bearer(result.json()))
        .status_code
        == 200
    )
    assert (
        native["client"].get(PREFIX + "/session", headers=bearer(first)).status_code
        == 401
    )


def test_native_recent_security_change_and_logout(native):
    pair = sign_in(native)
    with native["factory"].begin() as db:
        row = db.scalar(
            select(MobileSession).where(MobileSession.user_id == native["id"])
        )
        row.authenticated_at = sessions.utcnow() - timedelta(minutes=6)
    body = {
        "current_password": PASSWORD,
        "hashed_password": "NewNativePassword!123",
        "confirm_password": "NewNativePassword!123",
    }
    assert (
        native["client"]
        .post("/api/v1/auth/password/setup", json=body, headers=bearer(pair))
        .status_code
        == 401
    )
    pair = sign_in(native)
    result = native["client"].post(
        "/api/v1/auth/password/setup", json=body, headers=bearer(pair)
    )
    assert result.status_code == 200, result.text
    assert (
        native["client"].get(PREFIX + "/session", headers=bearer(pair)).status_code
        == 401
    )
    pair = sign_in(native, "NewNativePassword!123")
    assert (
        native["client"].post(PREFIX + "/logout", headers=bearer(pair)).status_code
        == 200
    )
    assert (
        native["client"].get(PREFIX + "/session", headers=bearer(pair)).status_code
        == 401
    )


def test_native_auth_size_limit_applies_to_announced_and_streamed_body(
    native, monkeypatch
):
    monkeypatch.setattr(settings, "AUTH_MAX_BODY_BYTES", 256)
    response = native["client"].post(PREFIX + "/login", content=b"x" * 300)
    assert response.status_code == 413
    response = native["client"].post(
        PREFIX + "/register", content=iter([b"x" * 150, b"x" * 150])
    )
    assert response.status_code == 413, response.text


def test_refresh_budget_is_per_credential_not_global(native, monkeypatch):
    from api.infrastructure.clients import create_redis_client
    import api.v1.app.cart.managers.cart_manager as cart_manager

    async def run():
        redis = create_redis_client(settings)
        monkeypatch.setattr(cart_manager, "response", redis)
        path = "/synthetic-refresh-" + uuid4().hex
        limiter = BrowserRateLimit(times=2, identity_field="refresh_token")

        def request(token):
            async def receive():
                return {
                    "type": "http.request",
                    "body": json.dumps({"refresh_token": token}).encode(),
                }

            return Request(
                {
                    "type": "http",
                    "method": "POST",
                    "path": path,
                    "headers": [],
                    "client": ("127.0.0.1", 1),
                    "route": type("Route", (), {"path": path})(),
                },
                receive,
            )

        try:
            for index in range(8):
                await limiter(request("synthetic-credential-" + str(index)))
            await limiter(request("synthetic-credential-0"))
            with pytest.raises(HTTPException) as error:
                await limiter(request("synthetic-credential-0"))
            assert error.value.status_code == 429
        finally:
            await redis.aclose()

    asyncio.run(run())

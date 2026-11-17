"""Real-store HTTP/OAuth/guest/ownership checks; no real provider operations."""

from uuid import UUID, uuid4
from urllib.parse import urlencode, urlsplit, parse_qs
import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.infrastructure.identity.limiting import BrowserRateLimit as RateLimiter
from sqlalchemy import select, delete
from sqlalchemy.exc import SQLAlchemyError, IntegrityError
from verification.test_browser_sessions import identity  # noqa: F401
from verification.test_durable_jobs import work  # noqa: F401
from api.infrastructure.identity import http, sessions, oauth, recovery
from api.infrastructure.identity.boundary import BrowserBoundary
from api.infrastructure.identity.models import (
    BrowserSession,
    RefreshCredential,
    OAuthIdentity,
    OAuthAttempt,
    SecurityAction,
    IdentityCart,
)
from api.v1.app.user.models.user_model import User
from api.v1.app.user.models.anonymous_user import AnonymousSession, GUEST_COOKIE
from api.v1.app.user.resources import anonymous_auth
from api.v1.app.store.models.store_model import Store
from api.v1.app.store.resources import store_resource
from api.v1.app.cart.resources import cart_resource, order_resource
from api.v1.database import db as database
from api.v1.database import transactions
from api.v1.utils.passwords import pwd_context
from api.v1.utils.config import settings
from api.v1.app.enums.enums import RoleType

pytestmark = pytest.mark.integration
PASSWORD = "SyntheticBrowserPassword!123"


@pytest.fixture
def browser(identity, monkeypatch):
    factory, ident = identity
    with factory.begin() as db:
        user = db.get(User, ident)
        user.hashed_password = pwd_context.hash(PASSWORD)
        user.email = str(ident) + "@example.com"
        email = user.email
    app = FastAPI()
    from main import app as production

    app.exception_handlers.update(production.exception_handlers)
    for router in [
        http.router,
        anonymous_auth.router,
        store_resource.router,
        cart_resource.router,
        order_resource.router,
    ]:
        app.include_router(router)
    for route in http.router.routes:
        for dependency in getattr(route, "dependencies", []):
            if isinstance(dependency.dependency, RateLimiter):
                app.dependency_overrides[dependency.dependency] = lambda: None

    def db_session():
        with factory() as db:
            yield db

    app.dependency_overrides[database.get_db] = db_session
    app.add_middleware(BrowserBoundary)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setattr(transactions, "SessionLocal", factory)
    import api.v1.app.user.models.anonymous_user as anonymous

    monkeypatch.setattr(anonymous, "SessionLocal", factory)
    users = {ident}
    guests = set()
    states = set()
    mail = []

    async def capture(email, token, purpose):
        mail.append((email, token, purpose))

    monkeypatch.setattr(recovery, "deliver", capture)
    data = {
        "app": app,
        "factory": factory,
        "id": ident,
        "email": email,
        "users": users,
        "guests": guests,
        "states": states,
        "mail": mail,
    }
    with TestClient(
        app, headers={"Origin": settings.CORS_ORIGINS[0]}, follow_redirects=False
    ) as client:
        data["client"] = client
        try:
            yield data
        finally:
            with factory.begin() as db:
                db.execute(
                    delete(IdentityCart).where(
                        IdentityCart.owner_id.in_(users | guests)
                    )
                )
                db.execute(
                    delete(AnonymousSession).where(AnonymousSession.id.in_(guests))
                )
                db.execute(delete(Store).where(Store.owner_id.in_(users)))
                db.execute(
                    delete(OAuthAttempt).where(OAuthAttempt.state_digest.in_(states))
                )
                db.execute(
                    delete(OAuthIdentity).where(OAuthIdentity.user_id.in_(users))
                )
                db.execute(
                    delete(SecurityAction).where(SecurityAction.user_id.in_(users))
                )
                ids = select(BrowserSession.id).where(BrowserSession.user_id.in_(users))
                db.execute(
                    delete(RefreshCredential).where(
                        RefreshCredential.session_id.in_(ids)
                    )
                )
                db.execute(
                    delete(BrowserSession).where(BrowserSession.user_id.in_(users))
                )
                db.execute(delete(User).where(User.id.in_(users - {ident})))


def csrf(client):
    result = client.get("/api/v1/auth/csrf")
    assert result.status_code == 200
    return {"X-CSRF-Token": result.json()["csrf_token"]}


def post(client, path, body=None):
    return client.post(path, json=body or {}, headers=csrf(client))


def login(b, client=None, email=None, password=PASSWORD):
    return post(
        client or b["client"],
        "/api/v1/auth/login",
        {"email": email or b["email"], "password": password},
    )


def guest(b):
    result = post(b["client"], "/api/v1/auth/create")
    assert result.status_code == 200
    ident = UUID(result.json()["user"]["id"])
    b["guests"].add(ident)
    return ident, b["client"].cookies[GUEST_COOKIE]


def test_http_lifecycle_private_bodies_and_cookie_revocation(browser):
    b = browser
    c = b["client"]
    assert login(b).status_code == 200
    names = sessions.cookie_names(settings)
    old_access = c.cookies[names["access"]]
    old_refresh = c.cookies[names["refresh"]]
    response = c.get("/api/v1/auth/session")
    assert (
        response.status_code == 200
        and response.headers["cache-control"] == "no-store, private"
    )
    assert set(response.json()) == {"user_data"}
    assert old_access not in response.text and old_refresh not in response.text
    assert post(c, "/api/v1/auth/refresh").status_code == 200
    assert c.cookies[names["refresh"]] != old_refresh
    assert post(c, "/api/v1/auth/logout").status_code == 200
    assert names["access"] not in c.cookies and names["refresh"] not in c.cookies
    c.cookies.set(names["access"], old_access)
    assert c.get("/api/v1/auth/session").status_code == 401


def test_csrf_rejects_login_cross_origin_and_get_logout(browser):
    b = browser
    c = b["client"]
    body = {"email": b["email"], "password": PASSWORD}
    assert c.post("/api/v1/auth/login", json=body).status_code == 403
    headers = csrf(c)
    assert (
        c.post(
            "/api/v1/auth/login",
            json=body,
            headers={**headers, "Origin": "http://evil.localhost:3000"},
        ).status_code
        == 403
    )
    assert c.get("/api/v1/auth/logout").status_code == 405
    assert login(b).status_code == 200
    assert c.post("/api/v1/auth/logout").status_code == 403
    assert c.get("/api/v1/auth/session").status_code == 200


def test_expired_access_refresh_and_replay_clear_cookies(browser):
    b = browser
    c = b["client"]
    assert login(b).status_code == 200
    names = sessions.cookie_names(settings)
    first = c.cookies[names["refresh"]]
    claims = jwt.decode(
        c.cookies[names["access"]],
        settings.SECRET_KEY.get_secret_value(),
        algorithms=["HS256"],
        audience=settings.AUTH_TOKEN_AUDIENCE,
    )
    expired = jwt.encode(
        {**claims, "exp": 1}, settings.SECRET_KEY.get_secret_value(), algorithm="HS256"
    )
    c.cookies.set(names["access"], expired, domain="testserver.local", path="/")
    assert c.get("/api/v1/auth/session").status_code == 401
    assert post(c, "/api/v1/auth/refresh").status_code == 200
    assert c.get("/api/v1/auth/session").status_code == 200
    c.cookies.set(names["refresh"], first, domain="testserver.local", path="/")
    assert post(c, "/api/v1/auth/refresh").status_code == 401
    assert names["access"] not in c.cookies and names["refresh"] not in c.cookies
    with b["factory"]() as db:
        assert db.get(BrowserSession, UUID(claims["sid"])).revoked_at


def test_no_bearer_fallback_and_storage_failure_is_private(browser, monkeypatch):
    b = browser
    c = b["client"]
    assert login(b).status_code == 200
    token = c.cookies[sessions.cookie_names(settings)["access"]]
    c.cookies.clear()
    assert (
        c.get(
            "/api/v1/auth/session", headers={"Authorization": "Bearer " + token}
        ).status_code
        == 401
    )
    c.cookies.set(sessions.cookie_names(settings)["access"], token)

    def unavailable(*args, **kwargs):
        raise SQLAlchemyError("PRIVATE_CANARY_DATABASE")

    monkeypatch.setattr(sessions, "authenticate", unavailable)
    response = c.get("/api/v1/auth/session")
    assert response.status_code == 503 and "PRIVATE_CANARY" not in response.text


def test_guest_claim_preserves_cart_once_and_invalidates_guest(browser):
    b = browser
    c = b["client"]
    ident, token = guest(b)
    item = {
        "user_id": str(b["id"]),
        "product_id": str(uuid4()),
        "product_name": "Synthetic",
        "store_id": str(uuid4()),
        "store_name": "Synthetic",
        "quantity": 2,
        "price": 1.0,
        "seller_id": str(uuid4()),
    }
    assert post(c, "/api/v1/cart/add", item).status_code == 200
    assert c.get("/api/v1/cart").json()["items"][0]["user_id"] == str(ident)
    assert login(b).status_code == 200
    assert GUEST_COOKIE not in c.cookies
    assert c.get("/api/v1/cart").json()["items"][0]["quantity"] == 2
    assert login(b).status_code == 200
    assert c.get("/api/v1/cart").json()["items"][0]["quantity"] == 2
    c.cookies.clear()
    c.cookies.set(GUEST_COOKIE, token)
    assert c.get("/api/v1/cart").status_code == 401


def test_guest_claim_rolls_back_if_session_commit_fails(browser, monkeypatch):
    b = browser
    c = b["client"]
    ident, _ = guest(b)
    with b["factory"].begin() as db:
        db.add(
            IdentityCart(
                owner_id=ident,
                items=[
                    {
                        "product_id": str(uuid4()),
                        "store_id": str(uuid4()),
                        "quantity": 1,
                    }
                ],
            )
        )

    def fail(*args, **kwargs):
        raise SQLAlchemyError("PRIVATE_CANARY_COMMIT")

    monkeypatch.setattr(sessions, "create", fail)
    assert login(b).status_code == 503
    with b["factory"]() as db:
        assert db.get(AnonymousSession, ident).linked_user_id is None
        assert db.get(IdentityCart, ident).items[0]["quantity"] == 1
        assert db.get(IdentityCart, b["id"]) is None


def oauth_start(b, monkeypatch):
    class Flow:
        def authorization_url(self, **kwargs):
            return "https://accounts.google.com/auth?" + urlencode(kwargs), kwargs[
                "state"
            ]

    monkeypatch.setattr(oauth, "flow", lambda state: Flow())
    result = post(b["client"], "/api/v1/auth/google/start")
    assert result.status_code == 200
    query = parse_qs(urlsplit(result.json()["authorization_url"]).query)
    state = query["state"][0]
    b["states"].add(sessions.digest(state))
    assert query["code_challenge_method"] == ["S256"] and query["nonce"] == [
        oauth.derived("oauth-nonce", state)
    ]
    return state


def test_oauth_state_cookie_binding_pkce_nonce_and_safe_redirect(browser, monkeypatch):
    b = browser
    c = b["client"]
    state = oauth_start(b, monkeypatch)
    subject = str(uuid4())
    email = subject + "@example.com"
    monkeypatch.setattr(
        oauth,
        "exchange",
        lambda state, code: {
            "sub": subject,
            "email": email,
            "email_verified": True,
            "nonce": oauth.derived("oauth-nonce", state),
            "name": "Synthetic Google",
        },
    )
    original = c.cookies[sessions.cookie_names(settings)["oauth"]]
    c.cookies.set(
        sessions.cookie_names(settings)["oauth"],
        "forged",
        domain="testserver.local",
        path="/",
    )
    invalid = c.get('/api/v1/auth/google/callback', params={'state': state, 'code': 'synthetic'})
    assert_oauth_failure(invalid, 'invalid_oauth')
    c.cookies.set(
        sessions.cookie_names(settings)["oauth"],
        original,
        domain="testserver.local",
        path="/",
    )
    response = c.get(
        "/api/v1/auth/google/callback",
        params={
            "state": state,
            "code": "synthetic",
            "return_url": "https://attacker.example",
        },
    )
    assert (
        response.status_code == 303
        and response.headers["location"]
        == settings.FRONTEND_URL.rstrip("/") + "/callback"
    )
    user = c.get("/api/v1/auth/session").json()["user_data"]
    b["users"].add(UUID(user["id"]))
    assert user["email"] == email and "token" not in response.headers["location"]
    def no_second_exchange(*args):
        raise AssertionError('A successful OAuth callback must not redeem its code again')
    monkeypatch.setattr(oauth, 'exchange', no_second_exchange)
    repeated = c.get('/api/v1/auth/google/callback', params={'state': state, 'code': 'synthetic'})
    assert repeated.status_code == 303
    assert repeated.headers['location'] == settings.FRONTEND_URL.rstrip('/') + '/callback'
    wrong_state = c.get('/api/v1/auth/google/callback', params={'state': 'unrelated', 'code': 'synthetic'})
    assert_oauth_failure(wrong_state, 'invalid_oauth')



@pytest.mark.parametrize("problem", ["nonce", "unverified", "existing"])
def test_oauth_rejects_wrong_nonce_unverified_email_and_automatic_account_link(
    browser, monkeypatch, problem
):
    b = browser
    state = oauth_start(b, monkeypatch)
    info = {
        "sub": str(uuid4()),
        "email": b["email"] if problem == "existing" else str(uuid4()) + "@example.com",
        "email_verified": problem != "unverified",
        "nonce": "forged"
        if problem == "nonce"
        else oauth.derived("oauth-nonce", state),
    }
    monkeypatch.setattr(oauth, "exchange", lambda *args: info)
    result = b["client"].get(
        "/api/v1/auth/google/callback", params={"state": state, "code": "synthetic"}
    )
    assert_oauth_failure(result, "account_link_required" if problem == "existing" else "invalid_identity")
    assert b["client"].get("/api/v1/auth/session").status_code == 401


def test_password_reset_one_use_revokes_existing_sessions(browser):
    b = browser
    c = b["client"]
    assert login(b).status_code == 200
    old = c.cookies[sessions.cookie_names(settings)["access"]]
    assert (
        post(c, "/api/v1/auth/forgot_password", {"email": b["email"]}).status_code
        == 200
    )
    token = b["mail"][-1][1]
    body = {
        "token": token,
        "hashed_password": "NewSyntheticPassword!123",
        "confirm_password": "NewSyntheticPassword!123",
    }
    assert post(c, "/api/v1/auth/reset_password", body).status_code == 200
    assert post(c, "/api/v1/auth/reset_password", body).status_code == 400
    c.cookies.set(sessions.cookie_names(settings)["access"], old)
    assert c.get("/api/v1/auth/session").status_code == 401
    c.cookies.clear()
    assert login(b, password="NewSyntheticPassword!123").status_code == 200


def test_store_owner_boundary_uniqueness_and_public_contract(browser):
    b = browser
    c = b["client"]
    with b["factory"].begin() as db:
        db.get(User, b["id"]).role = RoleType.MERCHANT
    assert login(b).status_code == 200
    payload = {
        "store_name": str(uuid4()),
        "location": "Synthetic Lagos",
        "business_hours": {"mon": ["09:00", "18:00"]},
    }
    result = post(c, "/api/v1/store/create", payload)
    assert result.status_code == 201
    store_id = result.json()["data"]["id"]
    assert (
        post(
            c, "/api/v1/store/create", {**payload, "store_name": str(uuid4())}
        ).status_code
        == 409
    )
    profile = c.get("/api/v1/store/public/" + store_id).json()
    assert (
        profile["verification_state"] == "unverified"
        and profile["merchant_presence"] == "away"
    )
    assert (
        profile["hours_timezone"] == "Africa/Lagos"
        and "owner_id" not in profile
        and "email" not in profile
    )
    headers = csrf(c)
    assert (
        c.patch(
            "/api/v1/store/update/" + store_id,
            json={"verification_state": "verified"},
            headers=headers,
        ).status_code
        == 422
    )
    other = uuid4()
    b["users"].add(other)
    with b["factory"].begin() as db:
        db.add(
            User(
                id=other,
                email=str(other) + "@example.com",
                first_name="Other",
                last_name="Merchant",
                role=RoleType.MERCHANT,
                email_verified=True,
                hashed_password=pwd_context.hash(PASSWORD),
            )
        )
    with TestClient(b["app"], headers={"Origin": settings.CORS_ORIGINS[0]}) as outsider:
        assert login(b, outsider, str(other) + "@example.com").status_code == 200
        assert (
            outsider.patch(
                "/api/v1/store/update/" + store_id,
                json={"store_name": "stolen"},
                headers=csrf(outsider),
            ).status_code
            == 404
        )
    with pytest.raises(IntegrityError):
        with b["factory"].begin() as db:
            db.add(
                Store(
                    store_name=str(uuid4()),
                    owner_id=b["id"],
                    location="Synthetic",
                    address="Synthetic",
                )
            )


def test_realtime_rejects_other_principal_and_rechecks_revocation(browser):
    from starlette.websockets import WebSocketDisconnect

    b = browser
    c = b["client"]
    assert login(b).status_code == 200
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect(
            "/api/v1/orders/notification/" + str(uuid4()),
            headers={"Origin": settings.CORS_ORIGINS[0]},
        ):
            pass
    with c.websocket_connect(
        "/api/v1/orders/notification/" + str(b["id"]),
        headers={"Origin": settings.CORS_ORIGINS[0]},
    ) as socket:
        with b["factory"].begin() as db:
            sessions.revoke_user(db, b["id"])
        with pytest.raises(WebSocketDisconnect):
            socket.send_text("ping")
            socket.receive_text()


def test_email_verification_one_use_and_role_rotation_preserve_authentication_age(
    browser,
):
    b = browser
    c = b["client"]
    email = str(uuid4()) + "@example.com"
    body = {
        "email": email,
        "password": PASSWORD,
        "first_name": "Synthetic",
        "last_name": "Registration",
    }
    assert post(c, "/api/v1/auth/register", body).status_code == 201
    with b["factory"]() as db:
        user = db.execute(select(User).where(User.email == email)).scalar_one()
        b["users"].add(user.id)
    assert login(b, email=email).status_code == 403
    token = b["mail"][-1][1]
    result = post(c, "/api/v1/auth/verify_email", {"token": token})
    assert result.status_code == 200 and "access_token" not in result.json()
    assert post(c, "/api/v1/auth/verify_email", {"token": token}).status_code == 400
    assert login(b, email=email).status_code == 200
    names = sessions.cookie_names(settings)
    original = c.cookies[names["access"]]
    original_claims = jwt.decode(
        original,
        settings.SECRET_KEY.get_secret_value(),
        algorithms=["HS256"],
        audience=settings.AUTH_TOKEN_AUDIENCE,
    )
    with b["factory"]() as db:
        original_time = db.get(
            BrowserSession, UUID(original_claims["sid"])
        ).authenticated_at
    assert post(c, "/api/v1/auth/role/select", {"role": "MERCHANT"}).status_code == 200
    assert c.get("/api/v1/auth/session").json()["user_data"]["role"] == "MERCHANT"
    current = c.cookies[names["access"]]
    claims = jwt.decode(
        current,
        settings.SECRET_KEY.get_secret_value(),
        algorithms=["HS256"],
        audience=settings.AUTH_TOKEN_AUDIENCE,
    )
    with b["factory"]() as db:
        assert (
            db.get(BrowserSession, UUID(claims["sid"])).authenticated_at
            == original_time
        )
    c.cookies.set(names["access"], original, domain="testserver.local", path="/")
    assert c.get("/api/v1/auth/session").status_code == 401


def test_suspension_revocation_survives_reactivation(browser):
    b = browser
    c = b["client"]
    assert login(b).status_code == 200
    with b["factory"].begin() as db:
        db.get(User, b["id"]).is_active = False
    assert c.get("/api/v1/auth/session").status_code == 401
    with b["factory"].begin() as db:
        db.get(User, b["id"]).is_active = True
    assert c.get("/api/v1/auth/session").status_code == 401


def test_authentication_body_limit_rejects_oversize_without_echo(browser):
    c = browser["client"]
    response = post(
        c,
        "/api/v1/auth/login",
        {"email": browser["email"], "password": "PRIVATE_BODY_CANARY" * 2000},
    )
    assert response.status_code == 413
    assert "PRIVATE_BODY_CANARY" not in response.text


def test_recovery_delivery_failure_does_not_disclose_account(browser, monkeypatch):
    async def failed(*args, **kwargs):
        return False

    monkeypatch.setattr(recovery, "send_email", failed)
    # Exercise the real delivery wrapper while replacing only SMTP.
    monkeypatch.setattr(recovery, "deliver", _real_deliver)
    c = browser["client"]
    known = post(c, "/api/v1/auth/forgot_password", {"email": browser["email"]})
    unknown = post(
        c, "/api/v1/auth/forgot_password", {"email": str(uuid4()) + "@example.com"}
    )
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json() == recovery.GENERIC


_real_deliver = recovery.deliver


def test_login_rejection_diagnostics_and_correct_password_verification_guidance(
    browser, caplog
):
    import logging

    caplog.set_level(logging.INFO, logger="martsplaza.diagnostics")
    b = browser
    assert login(b, password="WrongSyntheticPassword!123").status_code == 401
    assert "auth.login_password_rejected" in caplog.text
    caplog.clear()
    with b["factory"].begin() as db:
        db.get(User, b["id"]).email_verified = False
    result = login(b)
    assert (
        result.status_code == 403
        and result.json()["detail"] == "Verify your email before signing in"
    )
    assert b["email"] not in caplog.text and PASSWORD not in caplog.text


def test_google_callback_error_is_safe_and_has_diagnostic_code(
    browser, monkeypatch, caplog
):
    from requests.exceptions import SSLError
    import logging

    caplog.set_level(logging.INFO, logger="martsplaza.diagnostics")
    state = oauth_start(browser, monkeypatch)

    def failed(*args):
        raise SSLError("PRIVATE_OAUTH_CODE_AND_SECRET")

    monkeypatch.setattr(oauth, "exchange", failed)
    result = browser["client"].get(
        "/api/v1/auth/google/callback",
        params={"state": state, "code": "synthetic-code"},
    )
    assert_oauth_failure(result, "google_tls_failed")
    assert "PRIVATE_OAUTH" not in result.text + caplog.text


def test_real_redis_rate_limit_and_fail_closed(monkeypatch):
    import asyncio
    from redis.asyncio import Redis
    from redis.exceptions import ConnectionError
    from starlette.requests import Request
    from fastapi import HTTPException
    from types import SimpleNamespace
    from api.v1.app.cart.managers import cart_manager

    async def exercise():
        redis = Redis.from_url(settings.REDIS_URL.get_secret_value())
        monkeypatch.setattr(cart_manager, "response", redis)
        route = "/synthetic-limit/" + str(uuid4())

        async def receive():
            return {
                "type": "http.request",
                "body": b'{"email":"synthetic@example.com"}',
            }

        def request():
            return Request(
                {
                    "type": "http",
                    "method": "POST",
                    "path": route,
                    "headers": [],
                    "client": ("127.0.0.1", 1),
                    "route": SimpleNamespace(path=route),
                },
                receive=receive,
            )

        limiter = RateLimiter(times=2)
        try:
            await limiter(request())
            await limiter(request())
            with pytest.raises(HTTPException) as error:
                await limiter(request())
            assert error.value.status_code == 429
            assert int(error.value.headers["Retry-After"]) > 0
        finally:
            # Only this request's opaque keys; never flush the shared DB.
            import hashlib, hmac

            def key(value):
                return hmac.new(
                    settings.SECRET_KEY.get_secret_value().encode(),
                    value.encode(),
                    hashlib.sha256,
                ).hexdigest()

            await redis.delete(
                "auth-rate:{martsplaza-auth}:ip:" + key("127.0.0.1" + route),
                "auth-rate:{martsplaza-auth}:account:"
                + key("synthetic@example.com" + route),
            )
            await redis.aclose()

        class Down:
            async def eval(self, *args):
                raise ConnectionError("PRIVATE_REDIS_CANARY")

        monkeypatch.setattr(cart_manager, "response", Down())
        with pytest.raises(HTTPException) as error:
            await limiter(request())
        assert (
            error.value.status_code == 503
            and "PRIVATE_REDIS_CANARY" not in error.value.detail
        )

    asyncio.run(exercise())


def test_reset_unverified_account_keeps_verification_required_and_resend_unblocks(
    browser,
):
    b = browser
    c = b["client"]
    _, guest_token = guest(b)
    with b["factory"].begin() as db:
        db.get(User, b["id"]).email_verified = False
    assert login(b, password="WrongSyntheticPassword!123").status_code == 401
    blocked = login(b)
    assert blocked.status_code == 403
    assert blocked.headers["X-Auth-Error"] == "email_verification_required"
    assert (
        post(c, "/api/v1/auth/forgot_password", {"email": b["email"]}).status_code
        == 200
    )
    reset_token = b["mail"][-1][1]
    replacement = "ResetStillNeedsVerification!456"
    result = post(
        c,
        "/api/v1/auth/reset_password",
        {
            "token": reset_token,
            "hashed_password": replacement,
            "confirm_password": replacement,
        },
    )
    assert (
        result.status_code == 200
        and result.json()["email_verification_required"] is True
    )
    assert c.cookies[GUEST_COOKIE] == guest_token
    assert login(b, password=replacement).status_code == 403
    assert (
        post(
            c, "/api/v1/auth/resend_verification_email", {"email": b["email"]}
        ).status_code
        == 200
    )
    assert (
        post(c, "/api/v1/auth/verify_email", {"token": b["mail"][-1][1]}).status_code
        == 200
    )
    assert login(b, password=replacement).status_code == 200



def assert_oauth_failure(result, reason):
    assert result.status_code == 303
    assert result.headers['location'] == settings.FRONTEND_URL.rstrip('/') + '/login?error=' + reason
    assert result.headers['X-Auth-Error'] == reason
    assert result.headers['cache-control'] == 'no-store, private'


@pytest.mark.parametrize('method', ['password', 'google'])
def test_stale_guest_cookie_does_not_block_sign_in(browser, monkeypatch, method):
    b = browser
    c = b['client']
    c.cookies.set(GUEST_COOKIE, 'expired-synthetic-guest', domain='testserver.local', path='/')
    if method == 'password':
        response = login(b)
        assert response.status_code == 200
    else:
        state = oauth_start(b, monkeypatch)
        subject = str(uuid4())
        email = subject + '@example.com'
        monkeypatch.setattr(oauth, 'exchange', lambda *args: dict(sub=subject, email=email, email_verified=True, nonce=oauth.derived('oauth-nonce', state)))
        response = c.get('/api/v1/auth/google/callback', params={'state': state, 'code': 'synthetic'})
        assert response.status_code == 303 and response.headers['location'].endswith('/callback')
        b['users'].add(UUID(c.get('/api/v1/auth/session').json()['user_data']['id']))
    assert c.get('/api/v1/auth/session').status_code == 200
    assert GUEST_COOKIE not in c.cookies


def test_oauth_ineligible_known_user_returns_safe_error(browser, monkeypatch):
    b = browser
    subject = str(uuid4())
    with b['factory'].begin() as db:
        db.add(OAuthIdentity(subject=subject, user_id=b['id']))
        db.get(User, b['id']).is_active = False
    state = oauth_start(b, monkeypatch)
    monkeypatch.setattr(oauth, 'exchange', lambda *args: dict(sub=subject, email=b['email'], email_verified=True, nonce=oauth.derived('oauth-nonce', state)))
    result = b['client'].get('/api/v1/auth/google/callback', params={'state': state, 'code': 'synthetic'})
    assert_oauth_failure(result, 'account_unavailable')
    assert b['client'].get('/api/v1/auth/session').status_code == 401


def test_guest_claim_late_failure_rolls_back_only_guest_effects(browser, monkeypatch):
    from api.infrastructure.identity import guests
    b = browser
    def partial(db, token, user_id):
        cart = guests.cart_row(db, user_id)
        cart.items = [{'product_id': 'synthetic-partial', 'store_id': 'synthetic', 'quantity': 2}]
        db.flush()
        raise sessions.InvalidSession()
    monkeypatch.setattr(guests, 'claim', partial)
    assert login(b).status_code == 200
    with b['factory']() as db:
        row = db.get(IdentityCart, b['id'])
        assert row is None or row.items == []


def test_oauth_completion_is_not_acknowledged_by_another_session(browser, monkeypatch):
    b = browser
    c = b['client']
    state = oauth_start(b, monkeypatch)
    subject = str(uuid4())
    monkeypatch.setattr(oauth, 'exchange', lambda *args: dict(sub=subject, email=subject+'@example.com', email_verified=True, nonce=oauth.derived('oauth-nonce', state)))
    assert c.get('/api/v1/auth/google/callback', params={'state': state, 'code': 'synthetic'}).status_code == 303
    b['users'].add(UUID(c.get('/api/v1/auth/session').json()['user_data']['id']))
    # Login to the fixture's different account, replacing the completion session.
    assert login(b).status_code == 200
    assert_oauth_failure(c.get('/api/v1/auth/google/callback', params={'state': state, 'code': 'synthetic'}), 'invalid_oauth')


def test_oauth_session_failure_does_not_leave_an_orphan_account(browser, monkeypatch):
    b = browser
    state = oauth_start(b, monkeypatch)
    subject = str(uuid4())
    email = subject + '@example.com'
    monkeypatch.setattr(oauth, 'exchange', lambda *args: dict(sub=subject, email=email, email_verified=True, nonce=oauth.derived('oauth-nonce', state)))
    def fail(*args, **kwargs):
        raise SQLAlchemyError('PRIVATE_SYNTHETIC_SESSION_FAILURE')
    monkeypatch.setattr(sessions, 'create', fail)
    result = b['client'].get('/api/v1/auth/google/callback', params={'state': state, 'code': 'synthetic'})
    assert result.status_code == 503
    assert 'PRIVATE_SYNTHETIC' not in result.text
    with b['factory']() as db:
        assert db.scalar(select(User).where(User.email == email)) is None
        assert db.get(OAuthIdentity, subject) is None
        assert db.get(OAuthAttempt, sessions.digest(state)).completed_session_id is None



def test_oauth_guest_cart_conflict_preserves_atomic_account_creation(browser, monkeypatch):
    from fastapi import HTTPException
    b = browser
    state = oauth_start(b, monkeypatch)
    subject = str(uuid4())
    email = subject + '@example.com'
    monkeypatch.setattr(oauth, 'exchange', lambda *args: dict(sub=subject, email=email, email_verified=True, nonce=oauth.derived('oauth-nonce', state)))
    def conflict(*args):
        raise HTTPException(409, 'Resolve the full guest cart before linking it to this account.')
    monkeypatch.setattr(oauth, 'claim_for_sign_in', conflict)
    response = b['client'].get('/api/v1/auth/google/callback', params={'state': state, 'code': 'synthetic'})
    assert_oauth_failure(response, 'guest_cart_conflict')
    with b['factory']() as db:
        assert db.scalar(select(User).where(User.email == email)) is None
        assert db.get(OAuthIdentity, subject) is None

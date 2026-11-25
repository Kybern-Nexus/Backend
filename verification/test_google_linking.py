"""Explicit linking must prove the local password; Google email alone is insufficient."""

# ruff: noqa: F401, F811
import os
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from api.infrastructure.identity import oauth, oauth_links, sessions
from api.infrastructure.identity.models import OAuthIdentity, OAuthLinkIntent
from api.v1.app.user.models.user_model import User
from verification.test_identity_http import (
    PASSWORD,
    browser,
    csrf,
    identity,
    oauth_start,
    post,
    work,
)

pytestmark = pytest.mark.integration
BASE = "/api/v1/auth/google/link"


def challenge(b, monkeypatch):
    state = oauth_start(b, monkeypatch)
    subject = str(uuid4())
    monkeypatch.setattr(
        oauth,
        "exchange",
        lambda *args: {
            "sub": subject,
            "email": b["email"],
            "email_verified": True,
            "nonce": oauth.derived("oauth-nonce", state),
        },
    )
    result = b["client"].get(
        "/api/v1/auth/google/callback", params={"state": state, "code": "synthetic"}
    )
    assert result.status_code == 303
    assert result.headers["location"].endswith("/login?error=account_link_required")
    assert b["client"].get("/api/v1/auth/session").status_code == 401
    return subject


def test_password_confirmation_links_once_then_google_sign_in_is_seamless(
    browser, monkeypatch
):
    b = browser
    c = b["client"]
    subject = challenge(b, monkeypatch)
    response = c.get(BASE + "/pending")
    assert response.json()["email"] == b["email"]
    assert response.headers["cache-control"] == "no-store, private"
    old_cookies = dict(c.cookies)
    assert post(
        c,
        BASE + "/complete",
        {"email": b["email"], "password": PASSWORD, "acknowledged": True},
    ).json() == {"connected": True}
    assert c.get("/api/v1/auth/session").status_code == 200
    with b["factory"]() as db:
        assert db.get(OAuthIdentity, subject).user_id == b["id"]
        assert db.scalar(
            select(OAuthLinkIntent).where(OAuthLinkIntent.user_id == b["id"])
        ).consumed_at
    # A browser holding the original challenge cannot execute it again.
    c.cookies.update(old_cookies)
    assert (
        post(
            c,
            BASE + "/complete",
            {"email": b["email"], "password": PASSWORD, "acknowledged": True},
        ).status_code
        == 409
    )
    assert post(c, "/api/v1/auth/logout").status_code == 200
    c.cookies.clear()
    state = oauth_start(b, monkeypatch)
    monkeypatch.setattr(
        oauth,
        "exchange",
        lambda *args: {
            "sub": subject,
            "email": b["email"],
            "email_verified": True,
            "nonce": oauth.derived("oauth-nonce", state),
        },
    )
    result = c.get(
        "/api/v1/auth/google/callback", params={"state": state, "code": "synthetic"}
    )
    assert result.headers["location"].endswith("/callback")
    assert c.get("/api/v1/auth/session").status_code == 200


@pytest.mark.parametrize(
    "problem",
    ["csrf", "password", "browser", "expiry", "consent", "disabled", "changed_email"],
)
def test_invalid_confirmation_cannot_link_or_create_session(
    browser, monkeypatch, problem
):
    b = browser
    c = b["client"]
    subject = challenge(b, monkeypatch)
    with b["factory"].begin() as db:
        row = db.scalar(
            select(OAuthLinkIntent).where(OAuthLinkIntent.user_id == b["id"])
        )
        if problem == "expiry":
            row.expires_at = sessions.utcnow() - timedelta(seconds=1)
        if problem == "disabled":
            db.get(User, b["id"]).is_active = False
        if problem == "changed_email":
            db.get(User, b["id"]).email = str(uuid4()) + "@example.com"
    if problem == "browser":
        c.cookies.set(
            sessions.cookie_names(oauth.settings)["oauth"], "different-browser"
        )
    body = {
        "email": b["email"],
        "password": "wrong-password" if problem == "password" else PASSWORD,
        "acknowledged": problem != "consent",
    }
    response = (
        c.post(BASE + "/complete", json=body)
        if problem == "csrf"
        else post(c, BASE + "/complete", body)
    )
    assert response.status_code in (401, 403, 409)
    assert c.get("/api/v1/auth/session").status_code == 401
    with b["factory"]() as db:
        assert db.get(OAuthIdentity, subject) is None


def test_google_cannot_activate_an_unverified_account_with_someone_elses_password(
    browser, monkeypatch
):
    b = browser
    with b["factory"].begin() as db:
        db.get(User, b["id"]).email_verified = False
    subject = challenge(b, monkeypatch)
    assert b["client"].get(BASE + "/pending").json() == {"pending": False}
    assert (
        post(
            b["client"],
            BASE + "/complete",
            {"email": b["email"], "password": PASSWORD, "acknowledged": True},
        ).status_code
        == 409
    )
    with b["factory"]() as db:
        assert not db.get(User, b["id"]).email_verified
        assert db.get(OAuthIdentity, subject) is None


def test_cancel_keeps_password_account_and_does_not_connect_google(
    browser, monkeypatch
):
    b = browser
    subject = challenge(b, monkeypatch)
    assert post(b["client"], BASE + "/cancel").json() == {"cancelled": True}
    assert b["client"].get(BASE + "/pending").json() == {"pending": False}
    with b["factory"]() as db:
        assert db.get(OAuthIdentity, subject) is None


def test_concurrent_confirmation_creates_one_identity_and_one_session(
    browser, monkeypatch
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi.testclient import TestClient
    from sqlalchemy import func

    from api.infrastructure.identity.models import BrowserSession

    b = browser
    subject = challenge(b, monkeypatch)
    headers = csrf(b["client"])
    clients = [
        TestClient(b["app"], headers={"Origin": oauth.settings.CORS_ORIGINS[0]})
        for _ in range(2)
    ]
    for client in clients:
        client.cookies.update(b["client"].cookies)
    barrier = Barrier(2)

    def execute(client):
        barrier.wait(timeout=10)
        return client.post(
            BASE + "/complete",
            json={"email": b["email"], "password": PASSWORD, "acknowledged": True},
            headers=headers,
        ).status_code

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(execute, clients))
        assert sorted(results) == [200, 409]
        with b["factory"]() as db:
            assert db.get(OAuthIdentity, subject).user_id == b["id"]
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(BrowserSession)
                    .where(BrowserSession.user_id == b["id"])
                )
                == 1
            )
    finally:
        for client in clients:
            client.close()


def test_completed_link_audit_evidence_blocks_schema_downgrade(browser, monkeypatch):
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import DBAPIError

    b = browser
    subject = challenge(b, monkeypatch)
    assert (
        post(
            b["client"],
            BASE + "/complete",
            {"email": b["email"], "password": PASSWORD, "acknowledged": True},
        ).status_code
        == 200
    )
    migration = import_module(
        "api.v1.database.migrations.versions.r03a20261125b_oauth_link_intents"
    )
    with pytest.raises(DBAPIError), b["factory"].begin() as db:
        monkeypatch.setattr(
            migration, "op", Operations(MigrationContext.configure(db.connection()))
        )
        migration.downgrade()
    with b["factory"]() as db:
        assert db.get(OAuthIdentity, subject).user_id == b["id"]
        assert db.scalar(
            select(OAuthLinkIntent).where(OAuthLinkIntent.user_id == b["id"])
        ).consumed_at


def test_confirmation_cannot_switch_away_from_the_account_shown_in_the_form(
    browser, monkeypatch
):
    b = browser
    subject = challenge(b, monkeypatch)
    response = post(
        b["client"],
        BASE + "/complete",
        {
            "email": str(uuid4()) + "@example.com",
            "password": PASSWORD,
            "acknowledged": True,
        },
    )
    assert response.status_code == 409
    with b["factory"]() as db:
        assert db.get(OAuthIdentity, subject) is None
    assert b["client"].get("/api/v1/auth/session").status_code == 401


@pytest.mark.skipif(
    os.environ.get("MARTSPLAZA_GOOGLE_LINK_PROXY") != "1",
    reason="Opt-in real Next proxy acceptance requires the built sibling Frontend repository",
)
def test_real_next_proxy_completes_the_database_backed_link_and_cookie_session(
    browser, monkeypatch, browser_redis_lifespan
):
    import os
    import socket
    import subprocess
    import tempfile
    import threading
    import time
    from pathlib import Path
    from urllib.request import urlopen

    import httpx
    import uvicorn

    b = browser
    origin = "http://127.0.0.1:3011"
    monkeypatch.setattr(oauth.settings, "FRONTEND_URL", origin)
    monkeypatch.setattr(
        oauth.settings, "CORS_ORIGINS", [*oauth.settings.CORS_ORIGINS, origin]
    )
    subject = challenge(b, monkeypatch)
    for port in (3011, 8810):
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", port)) != 0, (
                "Refusing to reuse an existing server"
            )
    b["app"].router.lifespan_context = browser_redis_lifespan
    server = uvicorn.Server(
        uvicorn.Config(
            b["app"],
            host="127.0.0.1",
            port=8810,
            log_config=None,
            access_log=False,
            log_level="error",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    root = Path(__file__).resolve().parents[2] / "Frontend"
    node = os.environ.get("MARTSPLAZA_NODE_BINARY", "node")
    front = None
    try:
        with tempfile.TemporaryFile() as log:
            front = subprocess.Popen(
                [
                    node,
                    "node_modules/next/dist/bin/next",
                    "start",
                    "--hostname",
                    "127.0.0.1",
                    "--port",
                    "3011",
                ],
                cwd=root,
                env={
                    **os.environ,
                    "API_INTERNAL_URL": "http://127.0.0.1:8810",
                    "SITE_INDEXING_ENABLED": "false",
                },
                stdout=log,
                stderr=log,
            )
            for _ in range(100):
                assert front.poll() is None, (
                    "Frontend exited before real proxy acceptance"
                )
                try:
                    with urlopen(
                        origin + "/api/v1/auth/google/link/pending", timeout=1
                    ) as response:
                        if response.status == 200 and server.started:
                            break
                except OSError:
                    pass
                time.sleep(0.2)
            else:
                raise AssertionError("Real frontend/API bridge did not become ready")
            jar = httpx.Cookies()
            for name, value in b["client"].cookies.items():
                jar.set(name, value, domain="127.0.0.1", path="/")
            with httpx.Client(
                base_url=origin, headers={"Origin": origin}, cookies=jar, timeout=15
            ) as client:
                pending = client.get(BASE + "/pending")
                assert (
                    pending.status_code == 200 and pending.json()["email"] == b["email"]
                )
                assert pending.headers["cache-control"] == "no-store, private"
                assert client.get("/api/v1/auth/session").status_code == 401
                headers = csrf(client)
                completed = client.post(
                    BASE + "/complete",
                    headers=headers,
                    json={
                        "email": b["email"],
                        "password": PASSWORD,
                        "acknowledged": True,
                    },
                )
                assert completed.status_code == 200 and completed.json() == {
                    "connected": True
                }
                assert (
                    "access" not in completed.json()
                    and "refresh" not in completed.json()
                )
                cookies = completed.headers.get_list("set-cookie")
                assert any(
                    "access=" in value and "HttpOnly" in value for value in cookies
                )
                assert any(
                    "refresh=" in value and "HttpOnly" in value for value in cookies
                )
                assert any(
                    "google_link=" in value and "Max-Age=0" in value
                    for value in cookies
                )
                session = client.get("/api/v1/auth/session")
                assert session.status_code == 200 and session.json()["user_data"][
                    "id"
                ] == str(b["id"])
                assert client.get(BASE + "/pending").json() == {"pending": False}
            with b["factory"]() as db:
                assert db.get(OAuthIdentity, subject).user_id == b["id"]
    finally:
        if front is not None:
            front.terminate()
            try:
                front.wait(timeout=10)
            except subprocess.TimeoutExpired:
                front.kill()
                front.wait()
        server.should_exit = True
        thread.join(timeout=10)

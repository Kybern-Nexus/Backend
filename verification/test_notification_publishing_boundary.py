"""Legacy browser publishing cannot impersonate trusted notification workflows."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.infrastructure.identity import http
from api.v1.app.notifications import notification_resource
from api.v1.database.db import get_db


@pytest.mark.parametrize(
    "path,payload",
    [
        (
            "/api/v1/notifications/send",
            {
                "user_id": "00000000-0000-0000-0000-000000000001",
                "title": "Forged payment",
                "body": "Funds released",
            },
        ),
        (
            "/api/v1/notifications/email?user_id=00000000-0000-0000-0000-000000000001&subject=Forged&body=Funds",
            None,
        ),
    ],
)
def test_notification_publishing_denies_anonymous_and_authenticated_browser(
    monkeypatch, path, payload
):
    app = FastAPI()
    app.include_router(notification_resource.router)
    app.dependency_overrides[get_db] = lambda: object()
    publish = AsyncMock()
    email = AsyncMock()
    monkeypatch.setattr(
        notification_resource.NotificationManager, "create_notification", publish
    )
    monkeypatch.setattr(
        notification_resource.NotificationManager, "send_email_notification", email
    )

    def authenticate(db, token, settings):
        if token != "valid-session":
            raise http.sessions.InvalidSession()
        return SimpleNamespace(id="merchant"), object()

    def validate(db, cookies, headers, settings):
        if headers.get("X-CSRF-Token") != "valid-csrf":
            raise http.csrf.InvalidCSRF()

    monkeypatch.setattr(http.sessions, "authenticate", authenticate)
    monkeypatch.setattr(http.csrf, "validate", validate)
    with TestClient(app) as client:
        assert client.post(path, json=payload).status_code == 401
        client.cookies.set(
            http.sessions.cookie_names(http.settings)["access"], "valid-session"
        )
        assert client.post(path, json=payload).status_code == 403
        client.headers["X-CSRF-Token"] = "valid-csrf"
        response = client.post(path, json=payload)
        assert response.status_code == 403
        assert response.json()["detail"] == "Notification publishing is unavailable"
    publish.assert_not_awaited()
    email.assert_not_awaited()


def test_preferences_require_session_csrf_and_strict_recipient_owned_input(monkeypatch):
    from unittest.mock import Mock
    from uuid import uuid4
    app = FastAPI()
    app.include_router(notification_resource.router)
    db = Mock()
    app.dependency_overrides[get_db] = lambda: db
    user_id = uuid4()
    def authenticate(db, token, settings):
        if token != "valid-session":
            raise http.sessions.InvalidSession()
        return SimpleNamespace(id=user_id), object()
    def validate(db, cookies, headers, settings):
        if headers.get("X-CSRF-Token") != "valid-csrf":
            raise http.csrf.InvalidCSRF()
    monkeypatch.setattr(http.sessions, "authenticate", authenticate)
    monkeypatch.setattr(http.csrf, "validate", validate)
    result = {"in_app": True, "email": False, "revision": 1, "push_available": False}
    read = Mock(return_value=result)
    update = Mock(return_value=result)
    monkeypatch.setattr(notification_resource.choices, "preferences", read)
    monkeypatch.setattr(notification_resource.choices, "update_preferences", update)
    body = {"in_app": True, "email": False, "expected_revision": 0}
    with TestClient(app) as client:
        path = "/api/v1/notifications/preferences"
        assert client.get(path).status_code == 401
        assert client.put(path, json=body).status_code == 401
        client.cookies.set(http.sessions.cookie_names(http.settings)["access"], "valid-session")
        assert client.put(path, json=body).status_code == 403
        read_response = client.get(path)
        assert read_response.json() == result
        assert "no-store" in read_response.headers["cache-control"]
        client.headers["X-CSRF-Token"] = "valid-csrf"
        assert client.put(path, json={**body, "user_id": str(uuid4())}).status_code == 422
        assert client.put(path, json={**body, "email": "false"}).status_code == 422
        assert client.put(path, json={**body, "expected_revision": True}).status_code == 422
        response = client.put(path, json=body)
        assert response.status_code == 200 and response.json() == result
        assert "no-store" in response.headers["cache-control"]
    read.assert_called_once_with(db, user_id)
    assert update.call_args.args[1] == user_id
    update.assert_called_once()
    db.commit.assert_called_once()


def test_push_http_requires_csrf_and_binds_registration_to_sign_in(monkeypatch):
    from uuid import uuid4
    from unittest.mock import Mock
    from verification.test_push_subscriptions import body
    app = FastAPI()
    app.include_router(notification_resource.router)
    db = Mock()
    app.dependency_overrides[get_db] = lambda: db
    user_id, session_id, nonce = uuid4(), uuid4(), uuid4()
    def authenticate(db, token, settings):
        if token != "valid-session":
            raise http.sessions.InvalidSession()
        return SimpleNamespace(id=user_id), SimpleNamespace(id=session_id, csrf_nonce=nonce)
    def validate(db, cookies, headers, settings):
        if headers.get("X-CSRF-Token") != "valid-csrf":
            raise http.csrf.InvalidCSRF()
    monkeypatch.setattr(http.sessions, "authenticate", authenticate)
    monkeypatch.setattr(http.csrf, "validate", validate)
    status = Mock(return_value={"available": False, "registered": False, "delivery_available": False, "public_key": None})
    subscribe = Mock(return_value={"registered": True})
    unsubscribe = Mock(return_value={"registered": False})
    monkeypatch.setattr(notification_resource.push, "subscription_status", status)
    monkeypatch.setattr(notification_resource.push, "subscribe", subscribe)
    monkeypatch.setattr(notification_resource.push, "unsubscribe", unsubscribe)
    data = {"subscription": body(), "registration_token": str(nonce)}
    with TestClient(app) as client:
        path = "/api/v1/notifications/push"
        assert client.get(path).status_code == 401
        assert client.put(path, json=data).status_code == 401
        assert client.delete(path).status_code == 401
        client.cookies.set(http.sessions.cookie_names(http.settings)["access"], "valid-session")
        assert client.put(path, json=data).status_code == 403
        assert client.delete(path).status_code == 403
        assert "no-store" in client.get(path).headers["cache-control"]
        client.headers["X-CSRF-Token"] = "valid-csrf"
        assert client.put(path, json={**data, "registration_token": str(uuid4())}).status_code == 409
        subscribe.assert_not_called()
        response = client.put(path, json=data)
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        assert client.delete(path).status_code == 200
    assert subscribe.call_args.args[1:3] == (user_id, session_id)
    unsubscribe.assert_called_once_with(db, user_id, session_id)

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

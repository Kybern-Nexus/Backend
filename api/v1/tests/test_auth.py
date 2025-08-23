import pytest, logging, logging_loki
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch
from main import app
from api.v1.app.managers.auth_manager import AuthManager

client = TestClient(app)

@pytest.fixture
def mock_supabase():
    with patch("api.v1.app.managers.auth.supabase.auth") as mock_auth:
        yield mock_auth

def test_create_user_success(mock_supabase, caplog):
    mock_supabase.sign_up.return_value = AsyncMock(
        return_value={"user": {"email": "test@example.com", "user_metadata": {"first_name": "Test"}}}
    )

    response = client.post("/api/user", json={
        "email": "test@example.com",
        "hashed_password": "StrongPass123!",
        "phone": "1234567890",
        "first_name": "Test",
        "last_name": "User",
        "location": "Earth",
        "role": "buyer"
    })

    print(caplog.text)
    print(response.json())
    assert response.status_code == 201
    assert response.json() == {
        "message": "User created successfully",
        "user_data": {"first_name": "Test"}
    }

def test_update_user_profile(mock_supabase):
    mock_supabase.get_user.return_value = AsyncMock(
        return_value={"user": {"email": "test@example.com", "user_metadata": {"first_name": "Test"}}}
    )
    mock_supabase.update_user.return_value = AsyncMock(
        return_value={"user": {"user_metadata": {"first_name": "Updated"}}}
    )

    response = client.patch("/api/user/update", json={
        "first_name": "Updated"
    }, params={"user_id": "user123"})

    assert response.status_code == 200
    print(response.json())

def test_sign_in_user_with_passwd_and_email(mock_supabase):
    # Mocking the Supabase response with serializable data
    mock_supabase.sign_in_with_password.return_value = AsyncMock(
        return_value={
            "user": {"email": "test@example.com", "id": "user-123"},
            "session": {
                "access_token": "token-123",
                "refresh_token": "refresh-123",
            },
        }
    )

    response = client.post(
        "/api/user/sign-in/password-email",
        json={
            "email": "test@example.com",
            "hashed_password": "StrongPass123!",
        },
    )

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "test@example.com"

def test_reset_password(mock_supabase):
    mock_supabase.reset_password_for_email.return_value = AsyncMock(return_value={"message": "Reset email sent"})

    response = client.post("/api/user/reset-password", json={"email": "test@example.com"})

    assert response.status_code == 200
    print(response.json())

def disable_loki_logging():
    for handler in logging.root.handlers:
        if isinstance(handler, logging_loki.handlers.LokiHandler):
            logging.root.removeHandler(handler)

disable_loki_logging()
import pytest, logging
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock
from api.v1.app.managers.auth_manager import AuthManager

# Use the centralized mock_supabase_client fixture from conftest.py

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_create_user_success(client: TestClient, mock_supabase_client: MagicMock, caplog):
    mock_supabase_client.auth.sign_up.return_value = MagicMock(
        user={
            "email": "test@example.com",
            "user_metadata": {"first_name": "Test"}
        }
    )

    response = client.post("/api/v1/auth/register", json={
        "email": "test@example.com",
        "hashed_password": "StrongPass123!",
        "phone": "1234567890",
        "first_name": "Test",
        "last_name": "User",
        "role": "buyer"
    })

    print(caplog.text)
    print(response.json())
    assert response.status_code == 201
    assert response.json() == {
        "message": "User created successfully",
        "user_data": {"first_name": "Test"}
    }

def test_update_user_profile(client: TestClient, mock_supabase_client: MagicMock):
    mock_supabase_client.auth.get_user.return_value = MagicMock(
        user={
            "email": "test@example.com",
            "user_metadata": {"first_name": "Test"}
        }
    )
    mock_supabase_client.auth.update_user.return_value = MagicMock(
        user={
            "user_metadata": {"first_name": "Updated"}
        }
    )

    response = client.patch("/api/v1/user/update", json={
        "first_name": "Updated"
    })

    assert response.status_code == 200
    print(response.json())

def test_sign_in_user_with_passwd_and_email(client: TestClient, mock_supabase_client: MagicMock):
    # Mocking the Supabase response with serializable data
    mock_supabase_client.auth.sign_in_with_password.return_value = MagicMock(
        user=MagicMock(email="test@example.com", id="user-123"),
        session={
            "access_token": "token-123",
            "refresh_token": "refresh-123",
        },
    )

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "test@example.com",
            "hashed_password": "StrongPass123!",
        },
    )

    assert response.status_code == 200
    assert response.json()["user_data"]["email"] == "test@example.com"

def test_reset_password(client: TestClient, mock_supabase_client: MagicMock):
    mock_supabase_client.auth.reset_password_for_email.return_value = None # Supabase returns None on success

    response = client.post("/api/v1/user/password/reset", json={"email": "test@example.com"})

    assert response.status_code == 200
    assert response.json() == {"message": "Password reset link sent successfully", "user_data": "test@example.com"}

from fastapi.testclient import TestClient
from unittest.mock import MagicMock
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_signin_user_success(client: TestClient, mock_supabase_client: MagicMock):
    test_email = "test@example.com"
    test_password = "StrongPass123!"

    # Mock the Supabase sign_in_with_password call
    mock_supabase_client.auth.sign_in_with_password.return_value = MagicMock(
        user={
            "email": test_email,
            "id": "user-123"
        },
        session={
            "access_token": "mock_access_token",
            "refresh_token": "mock_refresh_token",
        },
    )

    payload = {
        "email": test_email,
        "hashed_password": test_password
    }
    response = client.post("/api/v1/auth/login", json=payload)

    assert response.status_code == 200
    assert "session" in response.json()
    assert "access_token" in response.json()["session"]
    assert response.json()["user_data"]["email"] == test_email

def test_signin_user_invalid_credentials(client: TestClient, mock_supabase_client: MagicMock):
    test_email = "invalid@example.com"
    test_password = "wrong_password"

    # Mock the Supabase sign_in_with_password call to return no user
    mock_supabase_client.auth.sign_in_with_password.return_value = MagicMock(
        user=None,
        session=None,
    )

    payload = {
        "email": test_email,
        "hashed_password": test_password
    }
    response = client.post("/api/v1/auth/login", json=payload)

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password"}

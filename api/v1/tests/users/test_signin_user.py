from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_signin_user_success(client: TestClient, mock_supabase_client: MagicMock):
    with patch("api.v1.app.managers.auth_manager.AuthManager.login") as mock_login:
        mock_login.return_value = {
            "message": "User logged in successfully",
            "user_data": {"email": "test@example.com", "id": "user-123"},
            "session": {"access_token": "mock_access_token", "refresh_token": "mock_refresh_token"},
        }
        test_email = "test@example.com"
        test_password = "StrongPass123!"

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
    with patch("api.v1.app.managers.auth_manager.AuthManager.login") as mock_login:
        from api.v1.utils.exceptions import InvalidCredentials
        mock_login.side_effect = InvalidCredentials(detail="Invalid email or password")
        test_email = "invalid@example.com"
        test_password = "wrong_password"

        payload = {
            "email": test_email,
            "hashed_password": test_password
        }
        response = client.post("/api/v1/auth/login", json=payload)

        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid email or password"}

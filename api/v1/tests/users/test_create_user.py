from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_create_user_success(fastapi_app, mock_supabase_client: MagicMock):
    client = TestClient(fastapi_app)
    with patch("api.v1.app.managers.auth_manager.AuthManager.register") as mock_register:
        mock_register.return_value = {
            "message": "User created successfully",
            "user_data": {
                "first_name": "New",
                "last_name": "User",
                "phone": "1234567890",
                "role": "buyer"
            }
        }

        payload = {
            "first_name": "New",
            "last_name": "User",
            "email": "newuser@example.com",
            "hashed_password": "StrongPass123!",
            "phone": "1234567890",
            "role": "buyer"
        }
        response = client.post("/api/v1/auth/register", json=payload)

        assert response.status_code == 201
        assert response.json()["message"] == "User created successfully"
        assert response.json()["user_data"]["first_name"] == "New"

def test_create_user_email_exists(fastapi_app, mock_supabase_client: MagicMock):
    client = TestClient(fastapi_app)
    with patch("api.v1.app.managers.auth_manager.AuthManager.register") as mock_register:
        from api.v1.utils.exceptions import InvalidCredentials
        mock_register.side_effect = InvalidCredentials(detail="User with this email already exists.")

        payload = {
            "first_name": "Existing",
            "last_name": "User",
            "email": "existing@example.com",
            "hashed_password": "StrongPass123!",
            "phone": "1234567890",
            "role": "buyer"
        }
        response = client.post("/api/v1/auth/register", json=payload)

        assert response.status_code == 401
        assert "User with this email already exists" in response.json()["detail"]

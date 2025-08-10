from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_admin_create_user_success(client: TestClient, mock_supabase_client: MagicMock):
    with patch("api.v1.app.admin.managers.auth.AdminAuthManager.create_user") as mock_create_user:
        mock_create_user.return_value = {
            "user": {
                "email": "admin_test@example.com",
                "user_metadata": {
                    "first_name": "Admin",
                    "last_name": "User",
                    "phone": "+2348123456789",
                    "role": "admin",
                    "location": "Lagos"
                }
            }
        }

        payload = {
            "first_name": "Admin",
            "last_name": "User",
            "email": "admin_test@example.com",
            "password": "AdminPass123!",
            "phone": "+2348123456789",
            "role": "admin",
            "location": "Lagos"
        }
        response = client.post("/admin/v1/auth/user", json=payload)

        assert response.status_code == 200
        assert response.json()['user']["email"] == "admin_test@example.com"
        assert response.json()['user']["user_metadata"]["first_name"] == payload["first_name"]

def test_admin_create_user_invalid_phone(client: TestClient, mock_supabase_client: MagicMock):
    with patch("api.v1.app.admin.managers.auth.AdminAuthManager.create_user") as mock_create_user:
        from fastapi import HTTPException, status
        mock_create_user.side_effect = HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Phone number must be in E.164 format.")

        payload = {
            "first_name": "Admin",
            "last_name": "User",
            "email": "admin_test@example.com",
            "password": "AdminPass123!",
            "phone": "1234567890",  # Invalid phone format
            "role": "admin",
            "location": "Lagos"
        }
        response = client.post("/admin/v1/auth/user", json=payload)

        assert response.status_code == 409
        assert "Phone number must be in E.164 format." in response.json()["detail"]

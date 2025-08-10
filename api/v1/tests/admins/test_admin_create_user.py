from fastapi.testclient import TestClient
from unittest.mock import MagicMock
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_admin_create_user_success(client: TestClient, mock_supabase_client: MagicMock):
    # Mock the Supabase admin invite_user_by_email call
    mock_supabase_client.auth.admin.invite_user_by_email.return_value = MagicMock(
        data=MagicMock(
            user=MagicMock(
                email="admin_test@example.com",
                user_metadata={
                    "first_name": "Admin",
                    "last_name": "User",
                    "phone": "+2348123456789",
                    "role": "admin"
                }
            )
        )
    )

    payload = {
        "first_name": "Admin",
        "last_name": "User",
        "email": "admin_test@example.com",
        "password": "AdminPass123!",
        "phone": "+2348123456789",
        "role": "admin"
    }
    response = client.post("/admin/v1/auth/user", json=payload)

    assert response.status_code == 200
    assert "user" in response.json()
    assert response.json()["user"]["user_metadata"]["first_name"] == payload["first_name"]
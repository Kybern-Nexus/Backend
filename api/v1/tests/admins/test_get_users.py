from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_admin_get_users_success(client: TestClient, mock_supabase_client: MagicMock):
    with patch("api.v1.app.admin.managers.auth.AdminAuthManager.get_all_users") as mock_get_all_users:
        mock_get_all_users.return_value = {
            "users": [
                {"id": "user1", "email": "user1@example.com"},
                {"id": "user2", "email": "user2@example.com"},
            ]
        }

        response = client.get("/admin/v1/auth/users")

        assert response.status_code == 200
        assert "users" in response.json()
        assert len(response.json()["users"]) == 2
        assert response.json()["users"][0]["email"] == "user1@example.com"
    assert response.json()["users"][0]["id"] == "user1"
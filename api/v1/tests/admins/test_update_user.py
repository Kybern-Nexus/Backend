from fastapi.testclient import TestClient
from unittest.mock import MagicMock
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_admin_update_user_success(client: TestClient, mock_supabase_client: MagicMock):
    from unittest.mock import patch
    user_id_to_update = "5d7489cc-2cf9-4e96-a855-47b07c0b956a"
    updated_email = "updated_admin@example.com"

    with patch("api.v1.app.admin.managers.auth.AdminAuthManager.update_a_user_by_id") as mock_update_user:
        mock_update_user.return_value = {
            "user": {
                "id": user_id_to_update,
                "email": updated_email,
                "user_metadata": {
                    "first_name": "Updated",
                    "last_name": "User",
                    "phone": "+2348123456789",
                    "role": "admin"
                }
            }
        }

        payload = {
            "first_name": "Updated",
            "last_name": "User",
            "email": updated_email,
            "phone": "+2348123456789",
            "role": "admin"
        }
        response = client.put(f"/admin/v1/auth/user/{user_id_to_update}", json=payload)

        assert response.status_code == 200
        assert "user" in response.json()
        assert response.json()["user"]["user_metadata"]["first_name"] == payload["first_name"]
        assert response.json()["user"]["email"] == updated_email

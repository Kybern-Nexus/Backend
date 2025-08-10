from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_admin_get_user_by_id_success(client: TestClient, mock_supabase_client: MagicMock):
    user_id_to_fetch = "1237205c-6a62-4e59-a1c8-b8662e95f744"
    with patch("api.v1.app.admin.managers.auth.AdminAuthManager.get_user_by_id") as mock_get_user_by_id:
        mock_get_user_by_id.return_value = {
            "user": {
                "id": user_id_to_fetch,
                "email": "test@example.com",
                "user_metadata": {
                    "first_name": "Test",
                    "last_name": "User",
                    "role": "buyer"
                }
            }
        }

        response = client.get(f"/admin/v1/auth/user/{user_id_to_fetch}")

        assert response.status_code == 200
        assert response.json()["user"]["id"] == user_id_to_fetch
        assert response.json()["user"]["email"] == "test@example.com"
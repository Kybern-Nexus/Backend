from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_admin_invite_user_success(client: TestClient, mock_supabase_client: MagicMock):
    test_email = "invite_test@example.com"
    with patch("api.v1.app.admin.managers.auth.AdminAuthManager.invite_a_user") as mock_invite_user:
        mock_invite_user.return_value = {"message": f"Invitation email sent to {test_email}"}

        payload = {
            "email": test_email
        }
        response = client.put("/admin/v1/auth/invite", json=payload)

        assert response.status_code == 200
        assert response.json() == {"message": f"Invitation email sent to {test_email}"}

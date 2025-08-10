from fastapi.testclient import TestClient
from unittest.mock import MagicMock
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_admin_invite_user_success(client: TestClient, mock_supabase_client: MagicMock):
    test_email = "invite_test@example.com"

    # Mock the Supabase admin invite_user_by_email call
    mock_supabase_client.auth.admin.invite_user_by_email.return_value = MagicMock(
        data=MagicMock(
            user=MagicMock(
                email=test_email,
                user_metadata={}
            )
        )
    )

    payload = {
        "email": test_email
    }
    response = client.put("/admin/v1/auth/user/invite", json=payload)

    assert response.status_code == 200
    assert response.json() == {"message": f"Invitation email sent to {test_email}"}
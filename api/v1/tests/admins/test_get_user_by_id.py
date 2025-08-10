from fastapi.testclient import TestClient
from unittest.mock import MagicMock
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_admin_get_user_by_id_success(client: TestClient, mock_supabase_client: MagicMock):
    user_id_to_fetch = "1237205c-6a62-4e59-a1c8-b8662e95f744"

    # Mock the Supabase admin get_user_by_id call
    mock_supabase_client.auth.admin.get_user_by_id.return_value = MagicMock(
        data=MagicMock(
            user=MagicMock(
                id=user_id_to_fetch,
                email="test@example.com",
                user_metadata={
                    "first_name": "Test",
                    "last_name": "User",
                    "role": "buyer"
                }
            )
        )
    )

    response = client.get(f"/admin/v1/auth/user/{user_id_to_fetch}")

    assert response.status_code == 200
    assert response.json()["user"]["id"] == user_id_to_fetch
    assert response.json()["user"]["email"] == "test@example.com"
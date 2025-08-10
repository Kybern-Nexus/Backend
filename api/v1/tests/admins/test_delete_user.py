from fastapi.testclient import TestClient
from unittest.mock import MagicMock
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_admin_delete_user_success(client: TestClient, mock_supabase_client: MagicMock):
    user_id_to_delete = "993a837c-40f0-4e4e-a1ff-88ccb1a785d5"

    # Mock the Supabase admin delete_user call
    mock_supabase_client.auth.admin.delete_user.return_value = MagicMock(
        data=None, # Supabase returns None on successful deletion
        error=None
    )

    response = client.delete(f"/admin/v1/auth/user/{user_id_to_delete}")

    assert response.status_code == 200
    assert response.json() == {"message": "User deleted successfully"}
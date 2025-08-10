from fastapi.testclient import TestClient
from unittest.mock import MagicMock
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_admin_get_users_success(client: TestClient, mock_supabase_client: MagicMock):
    # Mock the Supabase admin list_users call
    mock_supabase_client.auth.admin.list_users.return_value = MagicMock(
        data=MagicMock(
            users=[
                MagicMock(id="user1", email="user1@example.com"),
                MagicMock(id="user2", email="user2@example.com"),
            ]
        )
    )

    response = client.get("/admin/v1/auth/users")

    assert response.status_code == 200
    assert "users" in response.json()
    assert len(response.json()["users"]) == 2
    assert response.json()["users"][0]["id"] == "user1"
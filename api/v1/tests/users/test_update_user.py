from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
import pytest

class MockUser:
    def __init__(self, email, user_metadata):
        self.email = email
        self.user_metadata = user_metadata

class MockAuthResponse:
    def __init__(self, user, session=None):
        self.user = user
        self.session = session

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_update_user_profile_success(client: TestClient, mock_supabase_client: MagicMock):
    with patch("api.v1.app.managers.user_manager.UserManager.get_and_update_user") as mock_get_and_update_user:
        mock_get_and_update_user.return_value = {
            "message": "User updated successfully",
            "user_data": {
                "first_name": "New",
                "last_name": "User",
                "phone": "1112223333",
                "role": "buyer"
            }
        }

        payload = {
            "first_name": "New",
            "last_name": "User"
        }
        response = client.patch("/api/v1/user/update", json=payload)

        assert response.status_code == 200
        assert response.json()["message"] == "User updated successfully"
        assert response.json()["user_data"]["first_name"] == "New"

def test_update_user_profile_not_found(client: TestClient, mock_supabase_client: MagicMock):
    with patch("api.v1.app.managers.user_manager.UserManager.get_and_update_user") as mock_get_and_update_user:
        from api.v1.utils.exceptions import UserNotFound
        mock_get_and_update_user.side_effect = UserNotFound()

        payload = {
            "first_name": "New",
            "last_name": "User"
        }
        response = client.patch("/api/v1/user/update", json=payload)

        assert response.status_code == 404
        assert response.json() == {"detail": "User not found."}


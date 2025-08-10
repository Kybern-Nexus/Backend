from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_send_password_reset_link_success(client: TestClient, mock_supabase_client: MagicMock):
    test_email = "test@example.com"

    # Mock the Supabase reset_password_for_email call
    mock_supabase_client.auth.reset_password_for_email.return_value = None # Supabase returns None on success

    response = client.post(f"/api/v1/user/password/reset?email={test_email}")

    assert response.status_code == 200
    assert response.json() == {"message": "Password reset link sent successfully", "user_data": test_email}

def test_update_user_password_success(client: TestClient, mock_supabase_client: MagicMock):
    with patch("api.v1.app.managers.user_manager.UserManager.update_user_password") as mock_update_user_password:
        mock_update_user_password.return_value = {
            "message": "User password updated successfully",
            "user_data": {"message": "Password updated successfully"}
        }
        payload = {
            "hashed_password": "NewStrongPass123!",
            "confirm_password": "NewStrongPass123!"
        }
        response = client.patch("/api/v1/user/password/reset/new_password", json=payload)

        assert response.status_code == 200
        assert response.json()["message"] == "User password updated successfully"
        assert response.json()["user_data"] == {"message": "Password updated successfully"}

def test_update_user_password_mismatch(client: TestClient, mock_supabase_client: MagicMock):
    payload = {
        "hashed_password": "NewStrongPass123!",
        "confirm_password": "MismatchPass123!"
    }
    response = client.patch("/api/v1/user/password/reset/new_password", json=payload)

    assert response.status_code == 401
    assert "Passwords do not match" in response.json()["detail"]

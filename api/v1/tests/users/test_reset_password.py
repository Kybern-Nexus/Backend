from fastapi.testclient import TestClient
from unittest.mock import MagicMock
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_send_password_reset_link_success(client: TestClient, mock_supabase_client: MagicMock):
    test_email = "test@example.com"

    # Mock the Supabase reset_password_for_email call
    mock_supabase_client.auth.reset_password_for_email.return_value = None # Supabase returns None on success

    response = client.post("/api/v1/user/password/reset", json={"email": test_email})

    assert response.status_code == 200
    assert response.json() == {"message": "Password reset link sent successfully", "user_data": test_email}

def test_update_user_password_success(client: TestClient, mock_supabase_client: MagicMock):
    # Mock the Supabase update_user call
    mock_supabase_client.auth.update_user.return_value = MagicMock(
        user={
            "user_metadata": {"message": "Password updated successfully"}
        }
    )

    payload = {
        "hashed_password": "NewStrongPass123!",
        "confirm_password": "NewStrongPass123!"
    }
    response = client.patch("/api/v1/user/password/reset/new_password", json=payload)

    assert response.status_code == 200
    assert response.json() == {"message": "User password updated successfully", "user_data": {"message": "Password updated successfully"}}

def test_update_user_password_mismatch(client: TestClient, mock_supabase_client: MagicMock):
    payload = {
        "hashed_password": "NewStrongPass123!",
        "confirm_password": "MismatchPass123!"
    }
    response = client.patch("/api/v1/user/password/reset/new_password", json=payload)

    assert response.status_code == 400
    assert response.json() == {"detail": "Passwords do not match."}

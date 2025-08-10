import pytest, logging
from fastapi.testclient import TestClient
from unittest.mock import patch

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_create_user_success(client: TestClient, caplog):
    with patch("api.v1.app.managers.auth_manager.AuthManager.register") as mock_register:
        mock_register.return_value = {
            "message": "User created successfully",
            "user_data": {"first_name": "Test"}
        }
        response = client.post("/api/v1/auth/register", json={
            "email": "test@example.com",
            "hashed_password": "StrongPass123!",
            "phone": "1234567890",
            "first_name": "Test",
            "last_name": "User",
            "role": "buyer"
        })

        assert response.status_code == 201
        assert response.json()["message"] == "User created successfully"
        assert response.json()["user_data"]["first_name"] == "Test"

def test_update_user_profile(client: TestClient):
    with patch("api.v1.app.managers.user_manager.UserManager.get_and_update_user") as mock_update:
        mock_update.return_value = {
            "message": "User updated successfully",
            "user_data": {"first_name": "Updated"}
        }
        response = client.patch("/api/v1/user/update", json={
            "first_name": "Updated"
        })

        assert response.status_code == 200
        assert response.json()["message"] == "User updated successfully"
        assert "user_data" in response.json()

def test_sign_in_user_with_passwd_and_email(client: TestClient):
    with patch("api.v1.app.managers.auth_manager.AuthManager.login") as mock_login:
        mock_login.return_value = {
            "message": "User logged in successfully",
            "user_data": {"email": "test@example.com", "id": "user-123"},
            "session": {"access_token": "token-123", "refresh_token": "refresh-123"},
        }
        response = client.post(
            "/api/v1/auth/login",
            json={
                "email": "test@example.com",
                "hashed_password": "StrongPass123!",
            },
        )

        assert response.status_code == 200
        assert response.json()["user_data"]["email"] == "test@example.com"

def test_reset_password(client: TestClient):
    with patch("api.v1.app.managers.user_manager.UserManager.send_password_reset_link") as mock_reset:
        mock_reset.return_value = {"message": "Password reset link sent successfully"}
        response = client.post("/api/v1/user/password/reset?email=test@example.com")

        assert response.status_code == 200
        assert response.json() == {"message": "Password reset link sent successfully"}

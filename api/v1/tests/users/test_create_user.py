from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock


def test_create_user_success(fastapi_app, mock_supabase_client: MagicMock):
    client = TestClient(fastapi_app)
    # Configure the mock Supabase client for a successful sign-up
    mock_supabase_client.auth.sign_up.return_value = MagicMock(
        user={
            "email": "newuser@example.com",
            "user_metadata": {
                "first_name": "New",
                "last_name": "User",
                "phone": "1234567890",
                "role": "buyer"
            }
        }
    )

    payload = {
        "first_name": "New",
        "last_name": "User",
        "email": "newuser@example.com",
        "hashed_password": "StrongPass123!",
        "phone": "1234567890",
        "role": "buyer"
    }
    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 201
    assert response.json() == {
        "message": "User created successfully",
        "user_data": {
            "first_name": "New",
            "last_name": "User",
            "phone": "1234567890",
            "role": "buyer"
        }
    }

def test_create_user_email_exists(fastapi_app, mock_supabase_client: MagicMock):
    client = TestClient(fastapi_app)
    # Configure the mock Supabase client to simulate an existing user
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.execute.return_value = MagicMock(
        data=[{"email": "existing@example.com"}]
    )

    payload = {
        "first_name": "Existing",
        "last_name": "User",
        "email": "existing@example.com",
        "hashed_password": "StrongPass123!",
        "phone": "1234567890",
        "role": "buyer"
    }
    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 400
    assert response.json() == {"detail": "User with this email already exists."}

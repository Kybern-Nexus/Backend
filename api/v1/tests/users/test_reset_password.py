#!/usr/bin/python3


from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


# one needs to be logged in to be able to test this endpoint
def test_reset_password_user():
    payload = {
        "email": "ifeoluwadlove@gmail.com",
    }
    response = client.post("/api/user/reset-password", params=payload)
    print(type(response.json()))
    assert response.status_code == 200
    assert "message" in response.json()
    # assert "access_token" in response.json()["session"]

    # assert 'User created successfully' in response.json()["message"]


#!/usr/bin/python3


from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


def test_signin_user():

    payload = {
        "email": "dloveade@gmail.com",
        "hashed_password": "Ifeoluwa.1"
    }
    response = client.post("/api/user/sign-in/password-email", json=payload)
    assert response.status_code == 200
    assert "session" in response.json()
    assert "access_token" in response.json()["session"]

    # assert 'User created successfully' in response.json()["message"]


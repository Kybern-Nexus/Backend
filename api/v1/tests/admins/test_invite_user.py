#!/usr/bin/python3

from random import randint

from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


def test_invite_user():

    payload = {
        "email": "juliusyonwatade@gmail.com"
    }

    response = client.put(f"/admin/auth/invite", data=payload)
    assert response.status_code == 200


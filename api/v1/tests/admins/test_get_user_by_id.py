#!/usr/bin/python3

from random import randint

from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


def test_get_user_user():

    # this ID most be an existing one
    user_id = "1237205c-6a62-4e59-a1c8-b8662e95f744"

    response = client.get(f"/admin/auth/user/{user_id}")
    assert response.status_code == 200
    # assert "user_metadata" in response.


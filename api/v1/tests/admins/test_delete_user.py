#!/usr/bin/python3

from random import randint

from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


def test_delete_user():

    user_id = "993a837c-40f0-4e4e-a1ff-88ccb1a785d5"

    response = client.delete(f"/admin/auth/user/{user_id}")
    assert response.status_code == 200


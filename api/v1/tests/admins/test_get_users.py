#!/usr/bin/python3

from random import randint

from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


def test_get_users():

    response = client.get("/admin/auth/users")
    assert response.status_code == 200


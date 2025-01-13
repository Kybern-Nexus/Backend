#!/usr/bin/python3

from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


def test_invite_user():

    # payload = {
    #     "email": "ifeoluwadlove@gmail.com"
    # }
    #
    # response = client.put("/admin/auth/user/invite", json=payload)
    # print(response.json())
    # assert response.status_code == 200
    pass


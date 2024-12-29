#!/usr/bin/python3


from random import randint

from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


def test_create_user():

    # I could not mock the database from I don't see a way to do it using supabase, you need to keep on
    # changing the email for every test
    # generate random number
    rand_num = randint(0, 1000)
    # generate random phone number
    rand_int = randint(10, 99)

    payload = {
        "first_name": "Julius",
        "last_name": "Yonwatode",
        "email": f"juliusyonto{rand_num}@gmail.com",
        "password": "Jayboy99%$",
        "phone": f"+23481461{rand_int}907",
        "store_name": "Dare",
        "location": "Sango"
    }
    response = client.post("/admin/auth/user", json=payload)
    assert response.status_code == 200
    assert "user" in response.json()
    assert response.json()["user"]["user_metadata"]["first_name"] == payload["first_name"]


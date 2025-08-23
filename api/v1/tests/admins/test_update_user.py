#!/usr/bin/python3

from random import randint

from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


# this function only works when the user is logged in, so is very hard to test it, there should be another ways
def test_update_user():
    # generate random number
    rand_num = randint(0, 1000)
    # generate random phone number
    rand_int = randint(10, 99)

    user_id = "5d7489cc-2cf9-4e96-a855-47b07c0b956a"
    payload = {
        "first_name": "Julius",
        "last_name": "Yonwatode",
        "email": f"juliusyonto{rand_num}@gmail.com",
        "password": "Jayboy99%$",
        "phone": f"+23481461{rand_int}907",
        "store_name": "Dare",
        "location": "Sango"
    }
    response = client.put(f"/admin/auth/user/{user_id}", json=payload)
    print(response.json())
    assert response.status_code == 200
    assert "user" in response.json()
    assert response.json()["user"]["user_metadata"]["first_name"] == payload["first_name"]



#!/usr/bin/python3


from random import randint

from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


def test_create_user():

    # I could not mock the database from I don't see a way to do it using supabase, you need to keep on
    # changing the email for every test
    # generate random number
    # rand_num = randint(0, 1000)
    # payload = {
    #     "first_name": "Julius",
    #     "last_name": "Yonwatode",
    #     "email": f"juliusyonto{rand_num}@gmail.com",
    #     "hashed_password": "Jayboy99%$",
    #     "phone": "+2348146155907",
    #     "store_name": "Dare",
    #     "location": "Sango"
    # }
    # response = client.post("/api/user", json=payload)
    # print(response.json())
    # assert response.status_code == 201
    # assert "message" in response.json()
    # assert 'User created successfully' in response.json()["message"]
    pass


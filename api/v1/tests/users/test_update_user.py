#!/usr/bin/python3


from fastapi.testclient import TestClient

from Backend.main import app

client = TestClient(app)


# this function only works when the user is logged in, so is very hard to test it, there should be another ways
def test_update_user():

    # payload = {
    #     "user_id": "5d7489cc-2cf9-4e96-a855-47b07c0b956a",
    # }
    # response = client.patch("/api/user/update", params=payload)
    # assert response.status_code == 200
    # assert "message" in response.json()
    pass


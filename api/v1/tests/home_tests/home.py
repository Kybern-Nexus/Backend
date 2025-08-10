from fastapi.testclient import TestClient
import pytest

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_read_main(client: TestClient):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"message": "Welcome to the MartPlaza API."}
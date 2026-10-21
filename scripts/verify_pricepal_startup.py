import os
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
from main import app
from fastapi.testclient import TestClient

with TestClient(app) as client:
    assert client.get("/").status_code == 200
    schema = client.get("/openapi.json").json()
    assert "/api/v1/conversations/negotiations/{ident}/evaluate" in schema["paths"]
    assert (
        "/api/v1/conversations/negotiations/{ident}/decisions/{decision_id}/audit"
        in schema["paths"]
    )
print(
    "PASS: source API lifespan and Redis initialization; PricePal evaluation/audit routes mounted"
)

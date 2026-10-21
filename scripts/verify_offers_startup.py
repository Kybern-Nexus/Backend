"""Source API smoke with isolated synthetic settings and loopback Redis only."""

import os
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
from main import app
from fastapi.testclient import TestClient

with TestClient(app) as client:
    assert client.get("/").status_code == 200
    schema = client.get("/openapi.json").json()
    for path in (
        "/api/v1/conversations/negotiations/{ident}/offers",
        "/api/v1/conversations/offers/{ident}/summary",
        "/api/v1/conversations/offers/{ident}/accept",
    ):
        assert path in schema["paths"]
print(
    "PASS: source API lifespan, Redis initialization and offer/summary/acceptance routes mounted"
)

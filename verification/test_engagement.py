"""Real PostgreSQL retries, account privacy and withdrawn-product visibility."""

# ruff: noqa: F401,F811
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import Response, HTTPException
from verification.test_catalog import catalog, seeded, identity, work
from api.modules.engagement import http
from api.modules.catalog.models import CatalogProduct

pytestmark = pytest.mark.integration


def test_account_engagement_is_idempotent_and_private(catalog):
    factory, actor, _ = catalog
    pid, *_ = seeded(catalog)
    user, other = SimpleNamespace(id=actor), SimpleNamespace(id=uuid4())
    with factory() as db:
        for _ in range(3):
            http.add(pid, "like", Response(), user, db)
            http.add(pid, "save", Response(), user, db)
        assert http.count(pid, db) == {"like_count": 1}
        assert http.state(pid, Response(), user, db) == {"liked": True, "saved": True}
        response = Response()
        assert len(http.mine(response, "save", 1, 20, user, db)["items"]) == 1
        assert "private" in response.headers["cache-control"]
        assert http.mine(Response(), "save", 1, 20, other, db)["items"] == []
        assert http.state(pid, Response(), other, db) == {
            "liked": False,
            "saved": False,
        }
        http.remove(pid, "like", Response(), other, db)
        assert http.count(pid, db)["like_count"] == 1
        for _ in range(2):
            http.remove(pid, "like", Response(), user, db)
        assert http.count(pid, db)["like_count"] == 0
        assert http.state(pid, Response(), user, db)["saved"]


def test_withdrawn_product_does_not_leak_but_can_be_removed(catalog):
    factory, actor, _ = catalog
    pid, *_ = seeded(catalog)
    user = SimpleNamespace(id=actor)
    with factory() as db:
        http.add(pid, "save", Response(), user, db)
        db.get(CatalogProduct, pid).state = "archived"
        db.commit()
        assert http.mine(Response(), "save", 1, 20, user, db)["items"] == []
        with pytest.raises(HTTPException) as exc:
            http.add(pid, "like", Response(), user, db)
        assert exc.value.status_code == 404
        assert http.remove(pid, "save", Response(), user, db) == {"active": False}


def test_cookie_csrf_and_public_count_contract(catalog):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.infrastructure.identity import sessions
    from api.infrastructure.identity.http import router as auth_router
    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.v1.database.db import get_db
    from api.v1.app.user.models.user_model import User
    from api.v1.utils.config import settings

    factory, actor, _ = catalog
    pid, *_ = seeded(catalog)
    app = FastAPI()
    app.include_router(http.router)
    app.include_router(auth_router)
    app.add_middleware(BrowserBoundary)

    def database():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = database
    with factory.begin() as db:
        pair = sessions.create(db, db.get(User, actor), settings)
    base = f"/api/v1/engagement/products/{pid}"
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        assert client.get(base + "/likes").json() == {"like_count": 0}
        assert client.get("/api/v1/engagement/me?kind=save").status_code == 401
        assert client.put(base + "/like").status_code == 401
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        assert client.put(base + "/like").status_code == 403
        token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": token}
        for _ in range(2):
            response = client.put(base + "/like", headers=headers)
            assert response.status_code == 200
            assert "no-store" in response.headers["cache-control"]
        assert client.get(base + "/likes").json() == {"like_count": 1}
        assert client.put(base + "/invented", headers=headers).status_code == 422
        assert client.delete(base + "/like").status_code == 403
        assert client.delete(base + "/like", headers=headers).status_code == 200


@pytest.mark.parametrize("enabled", [False, True])
def test_account_engagement_learning_uses_current_server_consent(catalog, enabled):
    from api.modules.discovery.models import DiscoveryPreferences, DiscoverySignal
    from sqlalchemy import select

    factory, actor, _ = catalog
    pid, *_ = seeded(catalog)
    with factory.begin() as db:
        db.add(
            DiscoveryPreferences(
                user_id=actor, config={"personalization_enabled": enabled}
            )
        )
    with factory() as db:
        http.add(pid, "like", Response(), SimpleNamespace(id=actor), db)
        signal = db.scalar(
            select(DiscoverySignal).where(
                DiscoverySignal.user_id == actor,
                DiscoverySignal.product_id == pid,
                DiscoverySignal.kind == "like",
            )
        )
        assert bool(signal) == enabled
        assert http.count(pid, db)["like_count"] == 1

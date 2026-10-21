"""Store-owned managed images: real persistence, ownership and publication."""

# ruff: noqa: F811
from types import SimpleNamespace
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from verification.test_catalog import catalog  # noqa: F401
from verification.test_browser_sessions import identity  # noqa: F401
from verification.test_durable_jobs import work  # noqa: F401
from verification.test_search_media import raster
from api.modules.media.http import router
from api.infrastructure.identity.http import current_user
from api.v1.database.db import get_db
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


def test_logo_ownership_replacement_publication_and_input_validation(
    catalog, monkeypatch, tmp_path
):
    factory, actor, sid = catalog
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    app = FastAPI()
    app.include_router(router)

    def database():
        with factory() as db:
            yield db

    def owner():
        with factory() as db:
            return db.get(User, actor)

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[current_user] = owner
    with TestClient(app) as c:
        first = c.post(
            "/api/v1/media/merchant/store-logo",
            files={"file": ("logo.png", raster(), "image/png")},
        )
        assert first.status_code == 201
        ident = first.json()["id"]
        url = "/api/v1/media/public/" + ident + "/320.webp"
        public = c.get(url)
        assert (
            public.status_code == 200 and public.headers["content-type"] == "image/webp"
        )
        assert (
            c.post(
                "/api/v1/media/merchant/store-logo",
                files={"file": ("bad.svg", b"<svg/>", "image/svg+xml")},
            ).status_code
            == 422
        )
        app.dependency_overrides[current_user] = lambda: SimpleNamespace(
            id=uuid4(), role=RoleType.MERCHANT
        )
        assert c.delete("/api/v1/media/merchant/" + ident).status_code == 404
        assert (
            c.post(
                "/api/v1/media/merchant/store-logo",
                files={"file": ("logo.png", raster(), "image/png")},
            ).status_code
            == 404
        )
        app.dependency_overrides[current_user] = owner
        second = c.post(
            "/api/v1/media/merchant/store-logo",
            files={"file": ("logo.png", raster(), "image/png")},
        )
        assert second.status_code == 201 and c.get(url).status_code == 404
        second_url = "/api/v1/media/public/" + second.json()["id"] + "/320.webp"
        with factory.begin() as db:
            db.get(Store, sid).store_status = StoreStatus.SUSPENDED
        assert c.get(second_url).status_code == 404
        with factory.begin() as db:
            db.get(Store, sid).store_status = StoreStatus.ACTIVE
        assert (
            c.delete("/api/v1/media/merchant/" + second.json()["id"]).status_code == 204
        )
        assert c.get(second_url).status_code == 404

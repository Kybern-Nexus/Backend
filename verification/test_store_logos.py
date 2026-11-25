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
from verification.test_product_gallery import gallery  # noqa: F401
from verification.test_search_media import raster
from api.modules.media.http import router
from api.infrastructure.identity.http import current_user
from api.v1.database.db import get_db
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.v1.utils.config import settings
from api.modules.media import service
from api.modules.media.models import MediaAsset

pytestmark = pytest.mark.integration


def test_logo_survives_deployment_origin_change(gallery, monkeypatch):
    factory, client, _, sid, _ = gallery
    result = client.post(
        "/api/v1/media/merchant/store-logo",
        files={"file": ("logo.png", raster(), "image/png")},
    )
    assert result.status_code == 201
    from uuid import UUID
    from api.v1.app.store.managers.store_manager import public_store, StoreManager
    from api.v1.app.store.schemas.requests.store import StoreUpdateRequest

    ident = UUID(result.json()["id"])
    with factory() as db:
        assert db.get(Store, sid).logo_url == service.public_path(ident)
    monkeypatch.setattr(
        settings, "MEDIA_PUBLIC_ORIGIN", "https://next-deployment.example"
    )
    with factory() as db:
        store = db.get(Store, sid)
        assert public_store(store, db)["logo_url"] == service.url(ident)
        # A normal store edit preserves a stable reference as well.
        StoreManager(db.get(User, store.owner_id)).update_store(
            sid, StoreUpdateRequest(logo_url=service.url(ident)), db
        )
        assert db.get(Store, sid).logo_url == service.public_path(ident)
    assert client.get(service.public_path(ident)).status_code == 200


@pytest.mark.parametrize(
    "kind",
    [
        "old-origin",
        "product",
        "revoked",
        "query",
        "fragment",
        "userinfo",
        "substring",
        "other-store",
    ],
)
def test_legacy_logo_repair_requires_exact_owned_public_logo(gallery, kind):
    from importlib import import_module
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    factory, client, product, sid, _ = gallery
    ident = uuid4()
    other_owner, other_store = uuid4(), uuid4()
    legacy = "https://former-deployment.example" + service.public_path(ident)
    legacy = {
        "query": legacy + "?tracking=1",
        "fragment": legacy + "#image",
        "userinfo": legacy.replace("former-deployment", "user@former-deployment"),
        "substring": "https://former-deployment.example/logo?asset=" + str(ident),
    }.get(kind, legacy)
    migration = import_module(
        "api.v1.database.migrations.versions.r03b20261125c_stable_store_logos"
    )
    service.put(ident, service.transform(raster()))
    try:
        with factory.begin() as db:
            if kind == "other-store":
                db.add(
                    User(
                        id=other_owner,
                        first_name="Other",
                        last_name="Synthetic",
                        email=f"{other_owner}@example.test",
                        role=RoleType.MERCHANT,
                    )
                )
                db.flush()
                db.add(
                    Store(
                        id=other_store,
                        owner_id=other_owner,
                        store_name=str(other_store),
                        location="Synthetic",
                        address="Synthetic",
                    )
                )
                db.flush()
            db.add(
                MediaAsset(
                    id=ident,
                    store_id=other_store if kind == "other-store" else sid,
                    product_id=product if kind == "product" else None,
                    state="revoked" if kind == "revoked" else "public",
                )
            )
            db.get(Store, sid).logo_url = legacy
            db.flush()
            with Operations.context(MigrationContext.configure(db.connection())):
                migration.upgrade()
                migration.upgrade()  # Stable references are safe to replay.
            db.expire_all()
            store = db.get(Store, sid)
            assert store.logo_url == (
                service.public_path(ident) if kind == "old-origin" else legacy
            )
            assert service.trusted_logo(db, store) == (
                service.url(ident) if kind == "old-origin" else None
            )
        assert client.get(service.public_path(ident)).status_code == (
            200 if kind == "old-origin" else 404
        )
    finally:
        if kind == "other-store":
            with factory.begin() as db:
                db.delete(db.get(Store, other_store))
                db.flush()
                db.delete(db.get(User, other_owner))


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

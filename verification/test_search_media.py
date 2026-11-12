"""Real PostgreSQL/Elasticsearch projection and purpose-bound image acceptance."""

import os
from verification.isolation import test_search_url as isolated_search_url

from io import BytesIO
from uuid import uuid4
import json
import pytest
from PIL import Image
from fastapi import HTTPException, FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import select, update, delete
from pydantic import SecretStr, ValidationError
from verification.test_catalog import catalog, seeded  # noqa: F401
from verification.test_durable_jobs import work  # noqa: F401
from verification.test_browser_sessions import identity  # noqa: F401
from api.modules.catalog.models import CatalogProduct
from api.modules.catalog.schemas import ProductCreate
from api.modules.search.models import SearchState, SearchGeneration
from api.modules.search.projection import snapshot, request_projection
from api.modules.search.adapter import Elasticsearch, SearchUnavailable, MAPPING
from api.modules.search import pipeline
from api.modules.media import service as media
from api.modules.media.models import MediaAsset
from api.infrastructure.jobs.models import OutboxEvent
from api.v1.utils.config import settings


def raster(format="PNG", **kwargs):
    stream = BytesIO()
    Image.new("RGB", (640, 480), "red").save(stream, format=format, **kwargs)
    return stream.getvalue()


def test_clean_derivatives_strip_metadata_and_bound_dimensions():
    from PIL.PngImagePlugin import PngInfo

    metadata = PngInfo()
    metadata.add_text("private-canary", "GPS confidential")
    derivatives = media.transform(raster(pnginfo=metadata))
    for width, raw in derivatives.items():
        with Image.open(BytesIO(raw)) as image:
            assert image.format == "WEBP" and max(image.size) <= width
            assert not image.getexif() and "private-canary" not in image.info
            assert b"GPS confidential" not in raw


@pytest.mark.parametrize(
    "raw", [b'<svg onload="alert(1)"></svg>', b"%PDF-1.7", b"not an image"]
)
def test_nonraster_rejected(raw):
    with pytest.raises(HTTPException) as error:
        media.transform(raw)
    assert error.value.status_code == 422


def test_animation_and_size_limits(monkeypatch):
    with pytest.raises(HTTPException):
        media.transform(raster("GIF"))
    monkeypatch.setattr(settings, "MEDIA_MAX_BYTES", 1024)
    with pytest.raises(HTTPException) as error:
        media.transform(b"a" * 1025)
    assert error.value.status_code == 413
    monkeypatch.setattr(settings, "MEDIA_MAX_BYTES", 8388608)
    monkeypatch.setattr(settings, "MEDIA_MAX_PIXELS", 10000)
    with pytest.raises(HTTPException):
        media.transform(raster())


def test_arbitrary_url_and_mapping_private_fields_rejected():
    with pytest.raises(ValidationError):
        ProductCreate(
            name="x",
            category="x",
            asking_price_minor=100,
            image_url="https://private.example/evidence",
        )
    source = json.dumps(MAPPING)
    assert (
        "private_minimum" not in source
        and "on_hand" not in source
        and "reason" not in source
    )


@pytest.fixture
def search_index(monkeypatch):
    prefix = "verify-d03-" + uuid4().hex
    monkeypatch.setattr(settings, "SEARCH_INDEX", prefix)
    config = settings.model_copy(
        update={
            "SEARCH_URL": SecretStr(isolated_search_url(os.environ)),
            "SEARCH_API_KEY": SecretStr(""),
        }
    )
    adapter = Elasticsearch(config)
    yield adapter, prefix
    indices = adapter.request("GET", prefix + "*", allowed=(404,))
    if indices.status_code != 404:
        for name in indices.json():
            adapter.request("DELETE", name, allowed=(404,))
    adapter.close()


@pytest.mark.integration
def test_projection_revisions_rollback_and_public_allowlist(catalog):
    factory, actor, store = catalog
    ident, _, _ = seeded(catalog)
    with factory() as db:
        initial = db.get(SearchState, ident).revision
        product = db.get(CatalogProduct, ident)
        product.name = "Never committed"
        db.flush()
        assert db.get(SearchState, ident).revision > initial
        db.rollback()
    revision, doc = snapshot(factory, ident)
    assert revision == initial and doc["name"] == "Synthetic rice"
    assert not any(
        k in json.dumps(doc)
        for k in ("private_minimum", "reserved_base", "on_hand_base", "reason", "sku")
    )
    with factory.begin() as db:
        event = db.scalars(
            select(OutboxEvent).where(
                OutboxEvent.refs["product_id"].astext == str(ident)
            )
        ).first()
        request_projection(db, event)
    with factory() as db:
        assert db.get(SearchState, ident).requested_revision == initial
    with factory.begin() as db:
        db.get(CatalogProduct, ident).state = "archived"
    revision, doc = snapshot(factory, ident)
    assert revision > initial and doc["visible"] is False
    with factory.begin() as db:
        db.execute(delete(CatalogProduct).where(CatalogProduct.id == ident))
    assert snapshot(factory, ident)[1]["visible"] is False


@pytest.mark.integration
def test_real_elasticsearch_reorder_retry_rebuild_and_reconcile(catalog, search_index):
    factory, _, _ = catalog
    adapter, prefix = search_index
    ident, _, _ = seeded(catalog)
    try:
        name = pipeline.ensure(factory, adapter)
        pipeline.deliver(factory, adapter, ident)
        adapter.refresh(name)
        assert adapter.search(pipeline.alias(), "rice", None, None, 0, 20)
        revision, original = snapshot(factory, ident)
        with factory.begin() as db:
            db.get(CatalogProduct, ident).state = "archived"
            db.execute(
                update(SearchState)
                .where(SearchState.product_id == ident)
                .values(requested_revision=SearchState.revision)
            )
        assert pipeline.step(factory, adapter)
        adapter.upsert(
            name, str(ident), original, revision
        )  # delayed older write cannot resurrect
        adapter.refresh(name)
        assert not adapter.search(pipeline.alias(), "rice", None, None, 0, 20)
        assert (
            adapter.request("GET", name + "/_doc/" + str(ident)).json()["_source"][
                "visible"
            ]
            is False
        )
        with factory.begin() as db:
            db.get(CatalogProduct, ident).state = "published"

        def concurrent_change():
            with factory.begin() as db:
                db.get(CatalogProduct, ident).name = "Fresh rice"
            pipeline.deliver(factory, adapter, ident)

        rebuilt = pipeline.rebuild(factory, adapter, before_cutover=concurrent_change)
        adapter.refresh(rebuilt)
        assert adapter.search(pipeline.alias(), "Fresh", None, None, 0, 20)
        assert not adapter.search(pipeline.alias(), "Fresh", uuid4(), None, 0, 20)
        adapter.request("DELETE", rebuilt + "/_doc/" + str(ident))
        repaired = pipeline.reconcile(factory, adapter)
        adapter.refresh(repaired)
        assert adapter.search(pipeline.alias(), "Fresh", None, None, 0, 20)

        class Down:
            def upsert(self, *args):
                raise SearchUnavailable("synthetic outage")

        with factory.begin() as db:
            db.execute(
                update(SearchState)
                .where(SearchState.product_id == ident)
                .values(indexed_revision=0, requested_revision=SearchState.revision)
            )
        with pytest.raises(SearchUnavailable):
            pipeline.step(factory, Down())
        with factory() as db:
            state = db.get(SearchState, ident)
            assert (
                state.indexed_revision == 0
                and state.attempts == 1
                and state.lease_id is None
            )
    finally:
        with factory.begin() as db:
            db.execute(
                delete(SearchGeneration).where(SearchGeneration.name.startswith(prefix))
            )


@pytest.mark.integration
def test_public_media_visibility_and_revocation(catalog, tmp_path, monkeypatch):
    factory, _, store = catalog
    ident, _, _ = seeded(catalog)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    asset_id = uuid4()
    media.put(asset_id, media.transform(raster()))
    with factory.begin() as db:
        db.add(
            MediaAsset(id=asset_id, store_id=store, product_id=ident, state="public")
        )
        db.get(CatalogProduct, ident).image_url = media.url(asset_id)
    from api.modules.media.http import router
    from api.v1.database.db import get_db

    app = FastAPI()
    app.include_router(router)

    def db_session():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = db_session
    with TestClient(app) as client:
        response = client.get(f"/api/v1/media/public/{asset_id}/320.webp")
        assert (
            response.status_code == 200
            and response.headers["content-type"] == "image/webp"
        )
        assert response.headers["cache-control"].startswith("public, max-age=")
        assert (
            client.get(f"/api/v1/media/public/{asset_id}/999.webp").status_code == 404
        )
        with factory.begin() as db:
            db.get(CatalogProduct, ident).state = "draft"
        assert (
            client.get(f"/api/v1/media/public/{asset_id}/320.webp").status_code == 404
        )
        with factory.begin() as db:
            db.get(CatalogProduct, ident).state = "published"
            db.get(MediaAsset, asset_id).state = "revoked"
        assert (
            client.get(f"/api/v1/media/public/{asset_id}/320.webp").status_code == 404
        )


@pytest.mark.integration
def test_search_api_rechecks_visibility_scope_and_drops_poisoned_source(
    catalog, monkeypatch
):
    factory, _, _ = catalog
    ident, _, _ = seeded(catalog)
    from api.modules.search import http
    from api.v1.database.db import get_db
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.enums.enums import StoreStatus

    revision, _ = snapshot(factory, ident)
    hits = [
        {
            "_source": {
                "id": str(ident),
                "revision": revision,
                "private_minimum_minor": 1,
                "image_url": "https://private.example/evidence",
            }
        }
    ]

    class FakeSearch:
        def __init__(self, *args):
            pass

        def search(self, *args):
            return hits

        def close(self):
            pass

    monkeypatch.setattr(http, "Elasticsearch", FakeSearch)
    app = FastAPI()
    app.include_router(http.router)

    def connection():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = connection
    with TestClient(app) as client:
        response = client.get("/api/v1/search/products")
        assert len(response.json()["items"]) == 1
        assert (
            "private_minimum" not in response.text
            and "private.example" not in response.text
        )
        assert (
            client.get("/api/v1/search/products?store_id=" + str(uuid4())).json()[
                "items"
            ]
            == []
        )
        assert client.get("/api/v1/search/products?q=" + "x" * 101).status_code == 422
        with factory.begin() as db:
            db.get(CatalogProduct, ident).name = "Updated"
        assert (
            client.get("/api/v1/search/products").json()["items"] == []
        )  # old revision disappears immediately
        hits[0]["_source"]["revision"] = snapshot(factory, ident)[0]
        with factory.begin() as db:
            db.get(Store, catalog[2]).store_status = StoreStatus.SUSPENDED
        assert snapshot(factory, ident)[1]["visible"] is False
        assert client.get("/api/v1/search/products").json()["items"] == []

        def down(*args):
            raise SearchUnavailable("safe")

        monkeypatch.setattr(http, "Elasticsearch", down)
        response = client.get("/api/v1/search/products")
        assert response.status_code == 503 and response.headers["retry-after"] == "5"


@pytest.mark.integration
def test_media_owner_boundary_and_unmanaged_url_never_projected(
    catalog, tmp_path, monkeypatch
):
    factory, actor, store = catalog
    ident, _, _ = seeded(catalog)
    from types import SimpleNamespace
    from api.modules.media.http import router
    from api.infrastructure.identity.http import current_user
    from api.v1.database.db import get_db
    from api.v1.app.enums.enums import RoleType

    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    with factory.begin() as db:
        db.get(CatalogProduct, ident).image_url = "https://private.example/evidence"
    assert snapshot(factory, ident)[1]["image_url"] is None
    principal = SimpleNamespace(id=uuid4(), role=RoleType.MERCHANT)
    app = FastAPI()
    app.include_router(router)

    def connection():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = connection
    app.dependency_overrides[current_user] = lambda: principal
    with TestClient(app) as client:
        response = client.post(
            f"/api/v1/media/merchant/products/{ident}",
            files={"file": ("x.png", raster(), "image/png")},
        )
        assert response.status_code == 404 and not list(tmp_path.iterdir())
        principal.id = actor
        response = client.post(
            f"/api/v1/media/merchant/products/{ident}",
            files={"file": ("x.svg", b"<svg/>", "image/png")},
        )
        assert response.status_code == 422
        response = client.post(
            f"/api/v1/media/merchant/products/{ident}",
            files={"file": ("x.png", raster(), "image/png")},
        )
        assert response.status_code == 201
        image = response.json()
        principal.id = uuid4()
        assert client.delete("/api/v1/media/merchant/" + image["id"]).status_code == 404
        principal.id = actor
        assert client.delete("/api/v1/media/merchant/" + image["id"]).status_code == 204
        assert (
            client.get("/api/v1/media/public/" + image["id"] + "/768.webp").status_code
            == 404
        )


def test_upload_envelope_is_bounded_before_multipart_parsing(monkeypatch):
    from api.infrastructure.identity.boundary import BrowserBoundary

    monkeypatch.setattr(settings, "MEDIA_MAX_BYTES", 1024)
    app = FastAPI()
    app.add_middleware(BrowserBoundary)

    @app.post("/api/v1/media/merchant/products/{ident}")
    async def receive(ident: str, request: Request):
        await request.body()
        return {"unexpected": True}

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/media/merchant/products/x", content=b"x" * 70000
        )
        assert response.status_code == 413

        chunked = client.post(
            "/api/v1/media/merchant/products/x",
            content=iter([b"x" * 35000, b"x" * 35000]),
        )
        assert chunked.status_code == 413


def test_disallowed_tiff_parser_is_never_invoked(monkeypatch):
    from PIL import TiffImagePlugin

    raw = raster("TIFF")

    def forbidden_parser(*args, **kwargs):
        raise AssertionError("Untrusted disallowed format reached its parser")

    monkeypatch.setattr(TiffImagePlugin.TiffImageFile, "_open", forbidden_parser)
    with pytest.raises(HTTPException) as error:
        media.transform(raw)
    assert error.value.status_code == 422

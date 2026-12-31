"""Owned, explicit product photos; replay, visibility and legacy cover invariants."""

# ruff: noqa: F811
from uuid import UUID, uuid4
from io import BytesIO
import pytest
from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, func
from verification.test_catalog import catalog, seeded, identity, work  # noqa: F401
from api.modules.media import http, service
from api.modules.media.models import MediaAsset, ProductPhoto
from api.modules.catalog.models import CatalogProduct
from api.v1.database.db import get_db
from api.infrastructure.identity.http import current_user
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


def photo(color="red"):
    output = BytesIO()
    Image.new("RGB", (64, 48), color).save(output, format="PNG")
    return output.getvalue()


@pytest.fixture
def gallery(catalog, tmp_path, monkeypatch):
    factory, actor, store = catalog
    ident, _, _ = seeded(catalog)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    app = FastAPI()
    app.include_router(http.router)

    def connection():
        with factory() as db:
            yield db

    with factory() as db:
        user = db.get(User, actor)
    app.dependency_overrides[get_db] = connection
    app.dependency_overrides[current_user] = lambda: user
    with TestClient(app) as client:
        yield factory, client, ident, store, app


def upload(gallery, *, command=None, color="red", version=None):
    _, client, ident, _, _ = gallery
    data = {}
    if command:
        data["command_id"] = str(command)
    if version:
        data["expected_version"] = str(version)
    return client.post(
        f"/api/v1/media/merchant/products/{ident}",
        files={"file": ("photo.png", photo(color), "image/png")},
        data=data,
    )


def version(gallery):
    factory, _, ident, _, _ = gallery
    with factory() as db:
        return db.get(CatalogProduct, ident).version


def photos(gallery):
    factory, _, ident, _, _ = gallery
    with factory() as db:
        return service.trusted_gallery(db, db.get(CatalogProduct, ident))


def test_gallery_cover_order_revocation_and_private_draft_preview(gallery):
    factory, client, ident, _, _ = gallery
    first = upload(gallery).json()
    second = upload(gallery, color="blue").json()
    assert [p["id"] for p in photos(gallery)] == [first["id"], second["id"]]
    for entry in (first, second):
        assert (
            client.get(f"/api/v1/media/public/{entry['id']}/320.webp").status_code
            == 200
        )
    stale = version(gallery)
    response = client.patch(
        f"/api/v1/media/merchant/products/{ident}/gallery",
        json={
            "expected_version": stale,
            "asset_ids": [second["id"], first["id"]],
            "cover_id": second["id"],
        },
    )
    assert response.status_code == 200
    assert photos(gallery)[0]["id"] == second["id"]
    assert (
        client.patch(
            f"/api/v1/media/merchant/products/{ident}/gallery",
            json={
                "expected_version": stale,
                "asset_ids": [first["id"], second["id"]],
                "cover_id": first["id"],
            },
        ).status_code
        == 409
    )
    with factory.begin() as db:
        db.get(CatalogProduct, ident).state = "draft"
    assert client.get(f"/api/v1/media/public/{first['id']}/320.webp").status_code == 404
    preview = client.get(
        f"/api/v1/media/merchant/products/{ident}/photos/{first['id']}/320.webp"
    )
    assert (
        preview.status_code == 200
        and preview.headers["cache-control"] == "no-store, private"
    )
    removed = client.delete(
        f"/api/v1/media/merchant/products/{ident}/photos/{second['id']}",
        params={"expected_version": version(gallery)},
    )
    assert removed.status_code == 204
    assert [p["id"] for p in photos(gallery)] == [first["id"]]
    with factory() as db:
        assert db.get(CatalogProduct, ident).image_url == service.url(UUID(first["id"]))
        assert db.get(MediaAsset, UUID(second["id"])).state == "revoked"


def test_upload_replay_fingerprint_and_removed_command_never_reactivates(gallery):
    factory, client, ident, _, _ = gallery
    command = uuid4()
    old_version = version(gallery)
    first = upload(gallery, command=command, version=old_version)
    assert first.status_code == 201
    replay = upload(gallery, command=command, version=old_version)
    assert replay.status_code == 201 and replay.json() == first.json()
    assert len(photos(gallery)) == 1
    assert upload(gallery, command=command, color="blue").status_code == 409
    asset = first.json()["id"]
    assert (
        client.delete(
            f"/api/v1/media/merchant/products/{ident}/photos/{asset}",
            params={"expected_version": version(gallery)},
        ).status_code
        == 204
    )
    assert upload(gallery, command=command).status_code == 409
    assert photos(gallery) == []
    with factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(MediaAsset)
                .where(MediaAsset.product_id == ident)
            )
            == 1
        )


def test_gallery_limit_and_cross_product_asset_injection(gallery):
    _, client, ident, _, _ = gallery
    created = [upload(gallery).json() for _ in range(10)]
    assert len(photos(gallery)) == 10
    assert upload(gallery).status_code == 409
    response = client.patch(
        f"/api/v1/media/merchant/products/{ident}/gallery",
        json={
            "expected_version": version(gallery),
            "asset_ids": [p["id"] for p in created[:-1]] + [str(uuid4())],
            "cover_id": created[0]["id"],
        },
    )
    assert response.status_code == 409
    assert len(photos(gallery)) == 10


def test_legacy_cover_fallback_does_not_expose_historical_or_wrong_owner_assets(
    gallery,
):
    factory, client, ident, store, app = gallery
    original, historical = uuid4(), uuid4()
    with factory.begin() as db:
        db.add_all(
            [
                MediaAsset(id=original, store_id=store, product_id=ident),
                MediaAsset(id=historical, store_id=store, product_id=ident),
            ]
        )
        db.get(CatalogProduct, ident).image_url = service.url(original)
    assert [p["id"] for p in photos(gallery)] == [str(original)]
    with factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ProductPhoto)
                .where(ProductPhoto.product_id == ident)
            )
            == 0
        )
    assert client.get(f"/api/v1/media/public/{historical}/320.webp").status_code == 404
    new = upload(gallery).json()
    assert [p["id"] for p in photos(gallery)] == [str(original), new["id"]]
    app.dependency_overrides[current_user] = lambda: User(id=uuid4(), role="MERCHANT")
    assert upload(gallery).status_code in (403, 404)
    assert client.get(
        f"/api/v1/media/merchant/products/{ident}/photos/{original}/320.webp"
    ).status_code in (403, 404)


def test_failed_storage_writes_have_no_public_record_and_cleanup_partial_derivatives(
    gallery, monkeypatch
):
    factory, client, ident, _, _ = gallery

    def fail(ident, variants):
        path = service.local_path(ident, 320)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(variants[320])
        raise OSError("Synthetic object write failure")

    monkeypatch.setattr(service, "put", fail)
    # TestClient normally re-raises server exceptions; prove cleanup from that path.
    with pytest.raises(OSError):
        upload(gallery)
    assert photos(gallery) == []
    assert not list(service.Path(settings.MEDIA_ROOT).rglob("*.webp"))
    with factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(MediaAsset)
                .where(MediaAsset.product_id == ident)
            )
            == 0
        )


def test_commit_acknowledgement_loss_preserves_photo_and_replay(gallery, monkeypatch):
    from sqlalchemy.orm import Session

    original = Session.commit
    armed = [True]

    def commit_then_disconnect(db):
        original(db)
        if armed[0]:
            armed[0] = False
            raise OSError("Synthetic lost commit acknowledgement")

    monkeypatch.setattr(Session, "commit", commit_then_disconnect)
    command = uuid4()
    with pytest.raises(OSError):
        upload(gallery, command=command)
    committed = photos(gallery)
    assert len(committed) == 1
    asset = UUID(committed[0]["id"])
    assert service.local_path(asset, 320).is_file()
    replay = upload(gallery, command=command)
    assert replay.status_code == 201
    assert replay.json()["id"] == str(asset)
    assert photos(gallery) == committed
    assert service.local_path(asset, 1600).is_file()


@pytest.mark.parametrize("spoof", ["foreign-origin", "uuid-substring"])
def test_public_logo_requires_exact_managed_owned_reference(gallery, spoof):
    factory, client, _, store_id, _ = gallery
    from api.v1.app.store.models.store_model import Store

    asset_id = uuid4()
    service.put(asset_id, service.transform(photo()))
    with factory.begin() as db:
        db.add(MediaAsset(id=asset_id, store_id=store_id, product_id=None))
        store = db.get(Store, store_id)
        store.logo_url = service.url(asset_id)
    assert client.get(f"/api/v1/media/public/{asset_id}/320.webp").status_code == 200
    with factory.begin() as db:
        store = db.get(Store, store_id)
        store.logo_url = (
            "https://untrusted.invalid/api/v1/media/public/"
            + str(asset_id)
            + "/768.webp"
            if spoof == "foreign-origin"
            else "https://untrusted.invalid/logo?asset=" + str(asset_id)
        )
    assert client.get(f"/api/v1/media/public/{asset_id}/320.webp").status_code == 404
    with factory() as db:
        assert service.trusted_logo(db, db.get(Store, store_id)) is None


def test_untrusted_product_media_never_enters_cart_projection(gallery):
    factory, _, ident, _, _ = gallery
    from api.modules.catalog import service as catalog_service
    from api.modules.commerce import service as commerce_service, schemas
    from api.modules.commerce.models import Cart
    from api.modules.catalog.models import CatalogVariant, CatalogUnit
    from api.v1.app.enums.enums import RoleType
    from api.v1.app.user.models.user_model import User

    buyer_id = uuid4()
    try:
        with factory.begin() as db:
            product = db.get(CatalogProduct, ident)
            product.image_url = "https://untrusted.invalid/tracker.png"
            db.add(
                User(
                    id=buyer_id,
                    email=f"gallery-buyer-{buyer_id.hex[:10]}@example.test",
                    first_name="Gallery",
                    last_name="Buyer",
                    role=RoleType.BUYER,
                    email_verified=True,
                    is_active=True,
                )
            )
            db.flush()
            variant = db.scalar(
                select(CatalogVariant).where(CatalogVariant.product_id == ident)
            )
            unit = db.scalar(
                select(CatalogUnit).where(
                    CatalogUnit.variant_id == variant.id, CatalogUnit.name == "kg"
                )
            )
            result = commerce_service.put_item(
                db,
                buyer_id,
                schemas.PutItem(
                    product_id=ident,
                    variant_id=variant.id,
                    unit_id=unit.id,
                    quantity="0.5",
                    expected_revision=0,
                ),
            )
            assert result["stores"][0]["items"][0]["product_image_url"] is None
            assert catalog_service.product_dict(db, product)["image_url"] is None
    finally:
        with factory.begin() as db:
            db.execute(delete(Cart).where(Cart.owner_id == buyer_id))
            db.execute(delete(User).where(User.id == buyer_id))

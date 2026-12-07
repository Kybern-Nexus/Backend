"""Seller codes and absolute available stock retain exact, audited inventory."""

# ruff: noqa: F401,F811
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from api.modules.catalog import service, schemas
from api.modules.catalog.models import CatalogProduct, CatalogVariant, StockMovement
from api.v1.app.user.models.user_model import User
from verification.test_catalog import catalog, identity, work, seeded

pytestmark = pytest.mark.integration


def extra(db, actor, product, **values):
    return service.add_variant(
        db,
        db.get(User, actor),
        product,
        schemas.VariantCreate(
            units=[schemas.UnitCreate(name="kg", base_units_per_unit="1")], **values
        ),
    )


def test_automatic_codes_and_custom_codes_preserve_legacy_scope(catalog):
    product, ident, _ = seeded(catalog)
    second, _, _ = seeded(catalog)
    factory, actor, _ = catalog
    with factory.begin() as db:
        a = extra(db, actor, product)
        b = extra(db, actor, product, sku=" ")
        c = extra(db, actor, second, sku=a.sku)
        assert a.sku.startswith("MP-") and len(a.sku) == 35 and a.sku != b.sku
        assert c.sku == a.sku
        before = a.sku
        service.update_variant(
            db,
            db.get(User, actor),
            a.id,
            schemas.VariantUpdate(
                expected_version=a.version, sku=" ", attributes={"option": "Red"}
            ),
        )
        assert a.sku == before
        service.update_variant(
            db,
            db.get(User, actor),
            a.id,
            schemas.VariantUpdate(expected_version=a.version, sku="MY-CODE"),
        )
        assert a.sku == "MY-CODE" and db.get(CatalogVariant, ident).sku == "white"
        with pytest.raises(HTTPException) as duplicate:
            extra(db, actor, product, sku="MY-CODE")
        assert (
            duplicate.value.status_code == 409
            and duplicate.value.detail == service.CODE_IN_USE
        )
        with pytest.raises(HTTPException):
            service.update_variant(
                db,
                db.get(User, actor),
                b.id,
                schemas.VariantUpdate(expected_version=b.version, sku="MY-CODE"),
            )
        assert b.sku != "MY-CODE"


def test_generated_collision_retries_without_losing_product(catalog, monkeypatch):
    product, _, _ = seeded(catalog)
    factory, actor, _ = catalog
    values = iter(["white", "MP-NEW-CODE"])
    monkeypatch.setattr(service, "generated_sku", lambda: next(values))
    with factory.begin() as db:
        assert extra(db, actor, product).sku == "MP-NEW-CODE"
        assert db.get(CatalogProduct, product).name == "Synthetic rice"


def test_collision_retry_is_bounded(catalog, monkeypatch):
    product, _, _ = seeded(catalog)
    factory, actor, _ = catalog
    monkeypatch.setattr(service, "generated_sku", lambda: "white")
    with factory.begin() as db, pytest.raises(HTTPException) as caught:
        extra(db, actor, product)
    assert caught.value.status_code == 503


def test_concurrent_code_creation_is_serialized_by_product(catalog):
    product, _, _ = seeded(catalog)
    factory, actor, _ = catalog

    def create(code=None):
        try:
            with factory.begin() as db:
                return extra(db, actor, product, sku=code).sku
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=3) as pool:
        generated = list(pool.map(lambda _: create(), range(3)))
    assert len(set(generated)) == 3
    with ThreadPoolExecutor(max_workers=2) as pool:
        custom = list(pool.map(create, ["CUSTOM", "CUSTOM"]))
    assert sorted(map(str, custom)) == ["409", "CUSTOM"]


def test_available_stock_preserves_reservations_and_replay(catalog):
    product, ident, _ = seeded(catalog)
    factory, actor, _ = catalog
    with factory.begin() as db:
        variant = db.get(CatalogVariant, ident)
        variant.reserved_base = Decimal("2")
        variant.version += 1
        body = schemas.AvailabilityUpdate(
            command_id=uuid4(), expected_version=variant.version, available_quantity="3"
        )
        result, changed = service.set_availability(db, db.get(User, actor), ident, body)
        assert changed and result.on_hand_base == 5 and result.reserved_base == 2
        again, changed = service.set_availability(db, db.get(User, actor), ident, body)
        assert not changed and again.on_hand_base == 5
        assert (
            db.scalar(
                select(func.count())
                .select_from(StockMovement)
                .where(
                    StockMovement.variant_id == ident,
                    StockMovement.kind == "correction",
                )
            )
            == 1
        )
        with pytest.raises(HTTPException) as different:
            service.set_availability(
                db,
                db.get(User, actor),
                ident,
                body.model_copy(update={"available_quantity": Decimal("4")}),
            )
        assert different.value.status_code == 409
        with pytest.raises(HTTPException):
            service.set_availability(
                db,
                db.get(User, actor),
                ident,
                schemas.AvailabilityUpdate(
                    command_id=uuid4(),
                    expected_version=body.expected_version,
                    available_quantity="4",
                ),
            )
        zero = schemas.AvailabilityUpdate(
            command_id=uuid4(), expected_version=variant.version, available_quantity="0"
        )
        result, _ = service.set_availability(db, db.get(User, actor), ident, zero)
        assert result.on_hand_base == result.reserved_base == 2
        assert not service.variant_dict(
            db, db.get(CatalogProduct, product), result, private=True
        )["available"]
        count = db.scalar(
            select(func.count())
            .select_from(StockMovement)
            .where(StockMovement.variant_id == ident)
        )
        _, changed = service.set_availability(
            db,
            db.get(User, actor),
            ident,
            zero.model_copy(
                update={"command_id": uuid4(), "expected_version": variant.version}
            ),
        )
        assert (
            not changed
            and db.scalar(
                select(func.count())
                .select_from(StockMovement)
                .where(StockMovement.variant_id == ident)
            )
            == count
        )


def test_availability_respects_parent_version_and_ownership(catalog):
    product, ident, _ = seeded(catalog)
    factory, actor, _ = catalog
    with factory.begin() as db:
        variant = db.get(CatalogVariant, ident)
        body = schemas.AvailabilityUpdate(
            command_id=uuid4(),
            expected_version=variant.version,
            expected_product_version=1,
            available_quantity="2",
        )
        with pytest.raises(HTTPException) as stale:
            service.set_availability(db, db.get(User, actor), ident, body)
        assert stale.value.status_code == 409 and variant.on_hand_base == 10
        user = db.get(User, actor)
        user.role = "BUYER"
        with pytest.raises(HTTPException) as denied:
            service.set_availability(db, user, ident, body)
        assert denied.value.status_code == 403
        db.rollback()


def test_stock_conversion_is_never_guessed(catalog):
    factory, actor, _ = catalog
    with factory.begin() as db:
        user = db.get(User, actor)
        p = service.create_product(
            db,
            user,
            schemas.ProductCreate(
                name="Rice",
                category="Food",
                quantity_kind="measure",
                base_unit="kg",
                asking_price_minor=1000,
            ),
        )
        v = service.add_variant(
            db,
            user,
            p.id,
            schemas.VariantCreate(
                units=[
                    schemas.UnitCreate(
                        name="bag", description="Exactly 3 kg", base_units_per_unit="3"
                    )
                ]
            ),
        )
        with pytest.raises(HTTPException):
            service.set_availability(
                db,
                user,
                v.id,
                schemas.AvailabilityUpdate(
                    command_id=uuid4(),
                    expected_version=v.version,
                    available_quantity="1",
                ),
            )
        service.set_availability(
            db,
            user,
            v.id,
            schemas.AvailabilityUpdate(
                command_id=uuid4(), expected_version=v.version, available_quantity="3"
            ),
        )
        assert v.on_hand_base == 3
        movement = db.scalar(
            select(StockMovement).where(StockMovement.variant_id == v.id)
        )
        assert movement.quantity == 1 and movement.delta_base == 3


def test_actual_merchant_http_stock_and_validation_contract(catalog):
    from fastapi.testclient import TestClient
    from main import app
    from api.infrastructure.identity import sessions
    from api.v1.utils.config import settings

    product, ident, _ = seeded(catalog)
    factory, actor, _ = catalog
    with factory.begin() as db:
        token = sessions.create(db, db.get(User, actor), settings).access
    with TestClient(app) as client:
        client.cookies.set(sessions.cookie_names(settings)["access"], token)
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"Origin": settings.CORS_ORIGINS[0], "X-CSRF-Token": csrf}
        current = client.get(f"/api/v1/catalog/merchant/products/{product}").json()
        v = next(v for v in current["variants"] if v["id"] == str(ident))
        body = {
            "command_id": str(uuid4()),
            "available_quantity": "0",
            "expected_version": v["version"],
            "expected_product_version": current["version"],
        }
        path = f"/api/v1/catalog/merchant/variants/{ident}/availability"
        response = client.post(path, json=body, headers=headers)
        assert response.status_code == 200 and not response.json()["available"]
        assert (
            response.json()["on_hand_base"] == "0" and response.json()["stock_adjusted"]
        )
        assert client.post(path, json=body, headers=headers).status_code == 200
        invalid = client.post(
            path, json={**body, "available_quantity": -1}, headers=headers
        )
        assert (
            invalid.status_code == 422
            and "how many items" in invalid.json()["detail"][0]["msg"]
        )
        assert "input" not in invalid.json()["detail"][0]
        created = client.post(
            f"/api/v1/catalog/merchant/products/{product}/variants",
            json={"units": [{"name": "kg", "base_units_per_unit": "1"}]},
            headers=headers,
        )
        assert created.status_code == 201 and created.json()["sku"].startswith("MP-")
        assert "product_version" in created.json()

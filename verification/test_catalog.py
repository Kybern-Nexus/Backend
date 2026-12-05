"""Exact quantities, public privacy, authorization and real concurrent stock transactions."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4, UUID
import pytest
from fastapi import HTTPException, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, delete, func, update
from sqlalchemy.exc import DBAPIError
from pydantic import ValidationError
from verification.test_browser_sessions import identity  # noqa: F401
from verification.test_durable_jobs import work  # noqa: F401
from api.modules.catalog import service, schemas
from api.modules.catalog.models import (
    CatalogProduct,
    CatalogVariant,
    CatalogUnit,
    StockMovement,
)
from api.modules.catalog.precision import converted, decimal_quantity, line_amount
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.infrastructure.identity import sessions
from api.infrastructure.jobs.models import utcnow
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


@pytest.fixture
def catalog(identity):
    factory, actor = identity
    store_id = uuid4()
    with factory.begin() as db:
        db.get(User, actor).role = RoleType.MERCHANT
        db.add(
            Store(
                id=store_id,
                owner_id=actor,
                store_name=str(store_id),
                location="Synthetic Lagos",
                address="Synthetic",
            )
        )
    try:
        yield factory, actor, store_id
    finally:
        with factory.begin() as db:
            # Parent removal cascades only this fixture's history; direct history deletion is forbidden.
            db.execute(
                delete(CatalogProduct).where(CatalogProduct.store_id == store_id)
            )
            db.execute(delete(Store).where(Store.id == store_id))
            from api.modules.search.models import SearchState
            from api.infrastructure.jobs.models import (
                OutboxEvent,
                InboxReceipt,
                WorkReplayAudit,
            )
            from sqlalchemy import cast, String

            product_ids = select(cast(SearchState.product_id, String)).where(
                SearchState.store_id == store_id
            )
            event_ids = select(OutboxEvent.id).where(
                OutboxEvent.event_type == "catalog.project",
                OutboxEvent.refs["product_id"].astext.in_(product_ids),
            )
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(event_ids)))
            db.execute(
                delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(event_ids))
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(event_ids)))
            db.execute(delete(SearchState).where(SearchState.store_id == store_id))


def seeded(catalog, **overrides):
    factory, actor, _ = catalog
    with factory.begin() as db:
        user = db.get(User, actor)
        product = service.create_product(
            db,
            user,
            schemas.ProductCreate(
                **{
                    "name": "Synthetic rice",
                    "category": "Raw food",
                    "base_unit": "kg",
                    "quantity_kind": "measure",
                    "asking_price_minor": 100000,
                    "negotiable": True,
                    "private_minimum_minor": 80000,
                    **overrides,
                }
            ),
        )
        variant = service.add_variant(
            db,
            user,
            product.id,
            schemas.VariantCreate(
                sku="white",
                attributes={"grade": "premium"},
                units=[
                    schemas.UnitCreate(
                        name="kg",
                        base_units_per_unit="1",
                        minimum_quantity=".5".replace(".5", "0.5"),
                        increment="0.5",
                    ),
                    schemas.UnitCreate(
                        name="cup",
                        description="Merchant-measured 250g cup",
                        base_units_per_unit="0.25",
                    ),
                ],
            ),
        )
        unit = db.execute(
            select(CatalogUnit).where(
                CatalogUnit.variant_id == variant.id, CatalogUnit.name == "kg"
            )
        ).scalar_one()
        service.move_stock(
            db,
            user,
            variant.id,
            schemas.MovementCreate(
                command_id=uuid4(),
                unit_id=unit.id,
                kind="restock",
                quantity="10",
                reason="Opening stock",
            ),
        )
        product.state = "published"
        service.validate_publication(db, product)
        return product.id, variant.id, unit.id


def move(catalog, variant, unit, **kwargs):
    factory, actor, _ = catalog
    with factory.begin() as db:
        result = service.move_stock(
            db,
            db.get(User, actor),
            variant,
            schemas.MovementCreate(
                **{
                    "command_id": uuid4(),
                    "unit_id": unit,
                    "kind": "external_sale",
                    "quantity": "7",
                    "reason": "Sold through existing channel",
                    **kwargs,
                }
            ),
        )
        return result.id


@pytest.mark.parametrize(
    "value", [0.1, True, "0.0000001", "1e3", "NaN", "Infinity", "1000000000001"]
)
def test_quantity_inputs_refuse_floats_rounding_and_nonfinite(value):
    with pytest.raises((ValueError, ValidationError)):
        decimal_quantity(value)


def test_exact_conversion_and_money_rounding():
    assert converted(Decimal("3.5"), Decimal("1")) == Decimal("3.5")
    assert converted(Decimal("14"), Decimal("0.25")) == Decimal("3.5")
    assert line_amount(101, Decimal("0.5"), Decimal("1")) == 51
    assert line_amount(101, Decimal("0.5"), Decimal("1"), minimum=True) == 51
    assert line_amount(100, Decimal("0.501"), Decimal("1")) == 50
    assert line_amount(100, Decimal("0.501"), Decimal("1"), minimum=True) == 51
    with pytest.raises(ValueError):
        converted(Decimal("0.000001"), Decimal("0.000001"))


def test_bulk_custom_quantities_share_stock_and_hide_private_minimum(catalog):
    product, variant, unit = seeded(catalog)
    with catalog[0]() as db:
        quote = service.quote(db, product, variant, unit, Decimal("3.5"))
        assert (
            quote["base_quantity"] == "3.5"
            and quote["total_minor"] == 350000
            and not quote["stock_secured"]
        )
        cup = db.execute(
            select(CatalogUnit).where(
                CatalogUnit.variant_id == variant, CatalogUnit.name == "cup"
            )
        ).scalar_one()
        assert (
            service.quote(db, product, variant, cup.id, Decimal("14"))["total_minor"]
            == 350000
        )
        public = service.product_dict(db, service.public_product(db, product))
        import json

        assert "minimum_minor" not in json.dumps(
            public
        ) and "on_hand_base" not in json.dumps(public)
        assert public["variants"][0]["attributes"]["grade"] == "premium"
    move(catalog, variant, unit, quantity="3.5")
    with catalog[0]() as db:
        assert db.get(CatalogVariant, variant).on_hand_base == Decimal("6.5")
        with pytest.raises(HTTPException) as error:
            service.quote(db, product, variant, unit, Decimal("7"))
        assert error.value.status_code == 409


def test_publication_inherits_minimum_and_rejects_missing_or_excessive_floor(catalog):
    product, variant, _ = seeded(catalog)
    with catalog[0].begin() as db:
        p = db.get(CatalogProduct, product)
        v = db.get(CatalogVariant, variant)
        assert service.effective(p, v) == (100000, 80000)
        v.asking_price_minor = 70000
        db.flush()
        with pytest.raises(HTTPException):
            service.validate_publication(db, p)
        v.private_minimum_minor = 70000
        db.flush()
        service.validate_publication(db, p)  # equal is permitted
        p.private_minimum_minor = None
        v.private_minimum_minor = None
        db.flush()
        with pytest.raises(HTTPException):
            service.validate_publication(db, p)
        p.negotiable = False
        db.flush()
        service.validate_publication(db, p)


def test_counted_items_and_custom_unit_facts_are_required(catalog):
    with catalog[0].begin() as db:
        user = db.get(User, catalog[1])
        p = service.create_product(
            db,
            user,
            schemas.ProductCreate(
                name="Shoe", category="Fashion", asking_price_minor=500000
            ),
        )
        with pytest.raises(HTTPException):
            service.add_variant(
                db,
                user,
                p.id,
                schemas.VariantCreate(
                    sku="bad",
                    units=[
                        schemas.UnitCreate(
                            name="pair",
                            base_units_per_unit="0.5",
                            description="Half item",
                        )
                    ],
                ),
            )
        db.rollback()
    with pytest.raises(ValidationError):
        schemas.UnitCreate(name="paint bucket", description="Not measured")
    with catalog[0].begin() as db:
        p = service.create_product(
            db,
            db.get(User, catalog[1]),
            schemas.ProductCreate(
                name="Rice",
                category="Food",
                asking_price_minor=100000,
                quantity_kind="measure",
                base_unit="kg",
            ),
        )
        with pytest.raises(HTTPException):
            service.add_variant(
                db,
                db.get(User, catalog[1]),
                p.id,
                schemas.VariantCreate(
                    sku="bad",
                    units=[schemas.UnitCreate(name="cup", base_units_per_unit="0.25")],
                ),
            )
        db.rollback()


def test_idempotent_replay_and_payload_mismatch(catalog):
    _, variant, unit = seeded(catalog)
    command = uuid4()
    first = move(catalog, variant, unit, command_id=command, quantity="2")
    assert move(catalog, variant, unit, command_id=command, quantity="2") == first
    with pytest.raises(HTTPException) as error:
        move(catalog, variant, unit, command_id=command, quantity="3")
    assert error.value.status_code == 409
    with catalog[0]() as db:
        assert db.get(CatalogVariant, variant).on_hand_base == 8
        assert (
            db.scalar(
                select(func.count())
                .select_from(StockMovement)
                .where(StockMovement.variant_id == variant)
            )
            == 2
        )


def test_competing_external_sales_cannot_oversell(catalog):
    _, variant, unit = seeded(catalog)

    def attempt(_):
        try:
            move(catalog, variant, unit)
            return "sold"
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert sorted(map(str, results)) == ["409", "sold"]
    with catalog[0]() as db:
        assert db.get(CatalogVariant, variant).on_hand_base == 3


def test_concurrent_same_command_changes_stock_once(catalog):
    _, variant, unit = seeded(catalog)
    command = uuid4()
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(
            pool.map(
                lambda _: move(
                    catalog, variant, unit, command_id=command, quantity="2"
                ),
                range(2),
            )
        )
    assert ids[0] == ids[1]
    with catalog[0]() as db:
        assert db.get(CatalogVariant, variant).on_hand_base == 8


def test_transaction_rollback_history_immutability_and_reserved_stock(catalog):
    _, variant, unit = seeded(catalog)
    with pytest.raises(RuntimeError):
        with catalog[0].begin() as db:
            service.move_stock(
                db,
                db.get(User, catalog[1]),
                variant,
                schemas.MovementCreate(
                    command_id=uuid4(),
                    unit_id=unit,
                    kind="damage",
                    quantity="2",
                    reason="Synthetic damage",
                ),
            )
            raise RuntimeError("Rollback probe")
    with catalog[0].begin() as db:
        v = db.get(CatalogVariant, variant)
        assert v.on_hand_base == 10
        v.reserved_base = 4
    with pytest.raises(HTTPException):
        move(catalog, variant, unit, quantity="7")
    with pytest.raises(DBAPIError):
        with catalog[0].begin() as db:
            db.execute(
                update(StockMovement)
                .where(StockMovement.variant_id == variant)
                .values(reason="tampered")
            )
    with pytest.raises(DBAPIError):
        with catalog[0].begin() as db:
            db.execute(delete(StockMovement).where(StockMovement.variant_id == variant))
    with pytest.raises(DBAPIError):
        with catalog[0].begin() as db:
            db.execute(
                update(CatalogVariant)
                .where(CatalogVariant.id == variant)
                .values(on_hand_base=-1)
            )


def test_external_sale_provenance_corrections_and_versions(catalog):
    product, variant, unit = seeded(catalog)
    with catalog[0]() as db:
        old = db.get(CatalogVariant, variant).version
    move(
        catalog,
        variant,
        unit,
        quantity="2",
        external_total_minor=180000,
        expected_version=old,
    )
    with pytest.raises(HTTPException):
        move(catalog, variant, unit, quantity="1", expected_version=old)
    move(
        catalog,
        variant,
        unit,
        kind="correction",
        quantity="-0.5",
        reason="Measured stock correction",
    )
    with catalog[0]() as db:
        assert db.get(CatalogVariant, variant).on_hand_base == Decimal("7.5")
        sale = db.execute(
            select(StockMovement).where(
                StockMovement.variant_id == variant,
                StockMovement.kind == "external_sale",
            )
        ).scalar_one()
        dto = service.movement_dict(sale)
        assert (
            dto["external_total_minor"] == 180000
            and dto["commission_minor"] == 0
            and not dto["platform_payment_created"]
        )
        assert db.get(CatalogProduct, product).version > 1


def test_inactive_variant_wrong_unit_and_closed_store_cannot_quote(catalog):
    product, variant, unit = seeded(catalog)
    with catalog[0]() as db:
        with pytest.raises(HTTPException):
            service.quote(db, product, variant, uuid4(), Decimal("1"))
        with pytest.raises(HTTPException):
            service.quote(db, product, variant, unit, Decimal("0.6"))
    with catalog[0].begin() as db:
        db.get(CatalogVariant, variant).active = False
    with catalog[0]() as db:
        with pytest.raises(HTTPException) as error:
            service.quote(db, product, variant, unit, Decimal("1"))
        assert error.value.status_code == 409
    with catalog[0].begin() as db:
        db.get(Store, catalog[2]).store_status = StoreStatus.SUSPENDED
    with catalog[0]() as db:
        with pytest.raises(HTTPException) as error:
            service.public_product(db, product)
        assert error.value.status_code == 404


def test_http_cookie_csrf_ownership_drafts_and_public_allowlist(catalog, monkeypatch):
    from api.v1.database import db as database
    from api.modules.catalog.http import router
    from api.infrastructure.identity.http import router as auth_router
    from api.infrastructure.identity.boundary import BrowserBoundary

    factory, actor, _ = catalog
    app = FastAPI()
    app.include_router(router)
    app.include_router(auth_router)
    app.add_middleware(BrowserBoundary)

    def session():
        with factory() as db:
            yield db

    app.dependency_overrides[database.get_db] = session
    monkeypatch.setattr(database, "SessionLocal", factory)
    with factory.begin() as db:
        pair = sessions.create(db, db.get(User, actor), settings)
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as c:
        c.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        body = {"name": "Synthetic", "category": "Fashion", "asking_price_minor": 10000}
        assert c.post("/api/v1/catalog/merchant/products", json=body).status_code == 403
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
        h = {"X-CSRF-Token": csrf}
        response = c.post("/api/v1/catalog/merchant/products", json=body, headers=h)
        assert response.status_code == 201
        assert "no-store" in response.headers["cache-control"]
        product = response.json()
        ident = product["id"]
        detail = c.get("/api/v1/catalog/merchant/products/" + ident)
        assert detail.status_code == 200 and detail.json() == product
        assert "no-store" in detail.headers["cache-control"]
        from api.infrastructure.identity.http import current_user

        outsider = User(id=uuid4(), role=RoleType.MERCHANT)
        app.dependency_overrides[current_user] = lambda: outsider
        assert c.get("/api/v1/catalog/merchant/products/" + ident).status_code == 404
        del app.dependency_overrides[current_user]

        assert c.get("/api/v1/catalog/products/" + ident).status_code == 404
        assert (
            c.patch(
                "/api/v1/catalog/merchant/products/" + ident,
                json={"expected_version": product["version"], "state": "published"},
                headers=h,
            ).status_code
            == 422
        )
        assert (
            c.patch(
                "/api/v1/catalog/merchant/products/" + ident,
                json={"expected_version": 1, "store_id": str(uuid4())},
                headers=h,
            ).status_code
            == 422
        )
    # Role changes revoke the prior cookie; service enforces role even without HTTP dependency.
    with factory.begin() as db:
        db.get(User, actor).role = RoleType.BUYER
    with factory() as db:
        with pytest.raises(HTTPException) as error:
            service.owned_product(db, db.get(User, actor), UUID(ident))
        assert error.value.status_code == 403


def test_cross_merchant_stock_access_and_disabled_measure(catalog):
    product, variant, unit = seeded(catalog)
    with catalog[0]() as db:
        outsider = User(id=uuid4(), role=RoleType.MERCHANT)
        with pytest.raises(HTTPException) as error:
            service.owned_variant(db, outsider, variant)
        assert error.value.status_code == 404
    with catalog[0].begin() as db:
        v = db.get(CatalogVariant, variant)
        service.update_unit(
            db,
            db.get(User, catalog[1]),
            unit,
            schemas.UnitUpdate(expected_variant_version=v.version, active=False),
        )
    with catalog[0]() as db:
        with pytest.raises(HTTPException) as error:
            service.quote(db, product, variant, unit, Decimal("1"))
        assert error.value.status_code == 409
        public = service.product_dict(db, db.get(CatalogProduct, product))
        private = service.product_dict(
            db, db.get(CatalogProduct, product), private=True
        )
        assert len(public["variants"][0]["units"]) == 1
        assert len(private["variants"][0]["units"]) == 2


def test_fractional_kobo_cannot_make_listed_quote_below_private_floor(catalog):
    product, variant, unit = seeded(
        catalog, asking_price_minor=100, private_minimum_minor=100
    )
    with catalog[0].begin() as db:
        db.get(CatalogUnit, unit).increment = Decimal("0.001")
        db.flush()
        service.validate_publication(db, db.get(CatalogProduct, product))
    with catalog[0]() as db:
        result = service.quote(db, product, variant, unit, Decimal("0.501"))
        assert result["total_minor"] == 51
        assert "minimum" not in str(result)


def test_store_name_search_is_bounded_public_and_literal(catalog):
    from api.modules.catalog.http import router
    from api.v1.database.db import get_db

    factory, _, store_id = catalog
    app = FastAPI()
    app.include_router(router)

    def session():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = session
    with factory.begin() as db:
        db.get(Store, store_id).store_name = f"Store %_{store_id}"
    with TestClient(app) as client:
        response = client.get("/api/v1/catalog/stores", params={"q": f"%_{store_id}"})
        assert response.status_code == 200
        assert response.json()["items"] == [
            {
                "id": str(store_id),
                "name": f"Store %_{store_id}",
                "location": "Synthetic Lagos",
            }
        ]
        assert (
            client.get("/api/v1/catalog/stores", params={"q": "x"}).status_code == 422
        )
        assert (
            client.get("/api/v1/catalog/stores", params={"q": "  "}).json()["items"]
            == []
        )
        with factory.begin() as db:
            db.get(Store, store_id).deleted_at = utcnow()
        assert (
            client.get("/api/v1/catalog/stores", params={"q": f"%_{store_id}"}).json()[
                "items"
            ]
            == []
        )


@pytest.mark.parametrize(
    "on_hand,reserved,minimum,first,kg_available,cup_available",
    [
        ("0.4", "0", "0.5", "0.5", False, True),
        ("0.25", "0.01", "0.5", "0.5", False, False),
        ("0.5", "0.25", "0.5", "0.5", False, True),
        ("0.75", "0", "1", "1", False, True),
        ("1", "0", "1", "1", True, True),
    ],
)
def test_public_selection_availability_respects_exact_measures_and_reservations(
    catalog, on_hand, reserved, minimum, first, kg_available, cup_available
):
    """Positive stock alone is insufficient for a purchasable selling measure."""
    from api.modules.catalog.http import router
    from api.v1.database import db as database
    import json

    product, variant, unit = seeded(catalog)
    with catalog[0].begin() as db:
        stock = db.get(CatalogVariant, variant)
        stock.on_hand_base = Decimal(on_hand)
        stock.reserved_base = Decimal(reserved)
        db.get(CatalogUnit, unit).minimum_quantity = Decimal(minimum)
        db.flush()
        service.validate_publication(db, db.get(CatalogProduct, product))
        db.get(Store, catalog[2]).location = "Merchant's actual Lagos location"

    app = FastAPI()
    app.include_router(router)

    def session():
        with catalog[0]() as db:
            yield db

    app.dependency_overrides[database.get_db] = session
    with TestClient(app) as client:
        response = client.get("/api/v1/catalog/products/" + str(product))
        assert response.status_code == 200
        public = response.json()
        assert public["store"]["location"] == "Merchant's actual Lagos location"
        assert public["image_url"] is None  # No manufactured or arbitrary media.
        option = public["variants"][0]
        measures = {row["name"]: row for row in option["units"]}
        assert measures["kg"]["minimum_quantity"] == minimum
        assert measures["kg"]["minimum_order_quantity"] == first
        assert measures["kg"]["available"] is kg_available
        assert measures["cup"]["available"] is cup_available
        assert option["available"] is (kg_available or cup_available)
        serialized = json.dumps(public)
        assert not any(
            key in serialized
            for key in (
                "private_minimum",
                "on_hand_base",
                "reserved_base",
                "balance_after",
            )
        )
        for measure in measures.values():
            quote = client.get(
                f"/api/v1/catalog/products/{product}/quote",
                params={
                    "variant_id": str(variant),
                    "unit_id": measure["id"],
                    "quantity": measure["minimum_order_quantity"],
                },
            )
            assert quote.status_code == (200 if measure["available"] else 409)
            if measure["available"]:
                assert quote.json()["stock_secured"] is False
        # A public availability hint never enables ordering from a paused store.
        with catalog[0].begin() as db:
            db.get(Store, catalog[2]).accepting_orders = False
        paused = client.get("/api/v1/catalog/products/" + str(product)).json()
        assert paused["store"]["accepting_orders"] is False
        assert (
            client.get(
                f"/api/v1/catalog/products/{product}/quote",
                params={
                    "variant_id": str(variant),
                    "unit_id": str(unit),
                    "quantity": first,
                },
            ).status_code
            == 409
        )


def test_store_sitemap_inventory_is_public_bounded_and_tracks_visibility(catalog):
    from api.modules.catalog.http import router
    from api.v1.database.db import get_db

    factory, _, store_id = catalog
    app = FastAPI()
    app.include_router(router)

    def session():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = session
    with TestClient(app) as client:
        response = client.get("/api/v1/catalog/seo/stores")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-robots-tag"] == "noindex"
        body = response.json()
        item = next(item for item in body["items"] if item["id"] == str(store_id))
        with factory() as db:
            assert item["slug"] == db.get(Store, store_id).slug
        assert all(set(item) == {"id", "slug"} for item in body["items"])
        assert body["total"] >= 1
        assert client.get("/api/v1/catalog/seo/stores?size=1001").status_code == 422
        assert client.get("/api/v1/catalog/seo/stores?page=0").status_code == 422
        first = client.get("/api/v1/catalog/seo/stores?size=1").json()
        assert len(first["items"]) == 1
        assert first["total"] == body["total"]
        with factory.begin() as db:
            db.get(Store, store_id).store_status = StoreStatus.SUSPENDED
        assert not any(item["id"] == str(store_id) for item in client.get(
            "/api/v1/catalog/seo/stores"
        ).json()["items"])
        with factory.begin() as db:
            store = db.get(Store, store_id)
            store.store_status = StoreStatus.ACTIVE
            store.deleted_at = sessions.utcnow()
        assert not any(item["id"] == str(store_id) for item in client.get(
            "/api/v1/catalog/seo/stores"
        ).json()["items"])


def test_product_sitemap_and_public_reads_follow_current_catalog_facts(catalog):
    from api.modules.catalog.http import router
    from api.v1.database.db import get_db

    factory, _, store_id = catalog
    ident, variant_id, _ = seeded(catalog)
    app = FastAPI()
    app.include_router(router)

    def session():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = session
    with TestClient(app) as client:
        path = f"/api/v1/catalog/products/{ident}"
        inventory = "/api/v1/catalog/seo/products"
        response = client.get(path)
        assert response.headers["cache-control"] == "no-store"
        assert (
            client.get("/api/v1/catalog/products").headers["cache-control"]
            == "no-store"
        )
        assert {"id": str(ident)} in client.get(inventory).json()["items"]
        assert client.get(inventory + "?size=1001").status_code == 422
        first = client.get(inventory + "?size=1").json()
        assert len(first["items"]) == 1
        assert all(set(item) == {"id"} for item in first["items"])
        with factory.begin() as db:
            db.get(CatalogProduct, ident).asking_price_minor = 120000
            db.get(CatalogVariant, variant_id).on_hand_base = 0
        changed = client.get(path).json()
        assert changed["asking_price_minor"] == 120000
        assert not changed["variants"][0]["available"]
        # Sold-out product pages remain discoverable; purchasing is separately blocked.
        assert {"id": str(ident)} in client.get(inventory).json()["items"]
        with factory.begin() as db:
            db.get(CatalogProduct, ident).state = "draft"
        assert client.get(path).status_code == 404
        assert {"id": str(ident)} not in client.get(inventory).json()["items"]
        with factory.begin() as db:
            db.get(CatalogProduct, ident).state = "published"
            db.get(Store, store_id).store_status = StoreStatus.SUSPENDED
        assert client.get(path).status_code == 404
        assert {"id": str(ident)} not in client.get(inventory).json()["items"]

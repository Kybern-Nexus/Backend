"""Real session authorization and private canaries through the mounted API."""

# ruff: noqa: F811 - imported shared pytest fixtures
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from api.infrastructure.identity import sessions
from api.infrastructure.identity.models import BrowserSession, RefreshCredential
from api.modules.catalog.models import CatalogProduct
from api.modules.search.models import SearchState
from api.modules.search.projection import snapshot
from api.v1.app.enums.enums import RoleType
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.database.db import get_db
from api.v1.utils.config import settings
from main import app
from verification.test_browser_sessions import identity  # noqa: F401
from verification.test_catalog import catalog, seeded  # noqa: F401
from verification.test_durable_jobs import work  # noqa: F401

pytestmark = pytest.mark.integration
FLOOR = 824037
FORBIDDEN_KEYS = {
    "private_minimum_minor",
    "effective_private_minimum_minor",
    "on_hand_base",
    "reserved_base",
    "hashed_password",
    "owner_id",
    "email",
    "phone",
    "csrf_nonce",
    "refresh_token",
    "access_token",
}


def assert_public(value, markers):
    serialized = json.dumps(value)
    assert all(marker not in serialized for marker in markers)

    def walk(item):
        if isinstance(item, dict):
            assert not (FORBIDDEN_KEYS & item.keys())
            for child in item.values():
                walk(child)
        elif isinstance(item, list):
            for child in item:
                walk(child)
        elif isinstance(item, (str, int, float)):
            assert item not in (FLOOR, str(FLOOR), "8240.37")

    walk(value)


@pytest.fixture
def exposure(catalog, monkeypatch):
    factory, actor, store = catalog
    product, variant, unit = seeded(
        catalog, asking_price_minor=1000000, private_minimum_minor=FLOOR
    )
    outsiders = []
    tokens = {}
    owner_email = "private-owner-" + uuid4().hex + "@example.test"
    with factory.begin() as db:
        db.get(User, actor).email = owner_email
        tokens["owner"] = sessions.create(db, db.get(User, actor), settings).access
        for name, role in [("buyer", RoleType.BUYER), ("merchant", RoleType.MERCHANT)]:
            ident = uuid4()
            outsiders.append(ident)
            user = User(
                id=ident,
                email=uuid4().hex + "@example.test",
                first_name="Private",
                last_name="Canary",
                role=role,
                email_verified=True,
            )
            db.add(user)
            db.flush()
            tokens[name] = sessions.create(db, user, settings).access
            if name == "merchant":
                db.add(
                    Store(
                        owner_id=ident,
                        store_name="Other store " + uuid4().hex,
                        location="Synthetic Akure",
                        address="Synthetic",
                    )
                )

    def database():
        with factory() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    client = TestClient(
        app
    )  # Exercise middleware/routes; no service lifespan in this check.
    try:
        yield (
            factory,
            client,
            product,
            variant,
            unit,
            store,
            tokens,
            [owner_email, *tokens.values()],
        )
    finally:
        client.close()
        with factory.begin() as db:
            ids = db.query(BrowserSession.id).filter(
                BrowserSession.user_id.in_([actor, *outsiders])
            )
            db.execute(
                delete(RefreshCredential).where(RefreshCredential.session_id.in_(ids))
            )
            db.execute(
                delete(BrowserSession).where(
                    BrowserSession.user_id.in_([actor, *outsiders])
                )
            )
            db.execute(delete(Store).where(Store.owner_id.in_(outsiders)))
            db.execute(delete(User).where(User.id.in_(outsiders)))


def cookie(token):
    return {"Cookie": sessions.cookie_names(settings)["access"] + "=" + token}


@pytest.mark.parametrize(
    "principal,expected", [("anonymous", 401), ("buyer", 403), ("merchant", 404)]
)
def test_private_catalog_reads_require_real_owner_session(
    exposure, principal, expected
):
    _, client, product, variant, _, _, tokens, markers = exposure
    headers = {} if principal == "anonymous" else cookie(tokens[principal])
    for path in [
        f"/api/v1/catalog/merchant/products/{product}",
        "/api/v1/catalog/merchant/products",
        f"/api/v1/catalog/merchant/variants/{variant}/movements",
    ]:
        result = client.get(path, headers=headers)
        own_empty_list = (
            principal == "merchant" and path == "/api/v1/catalog/merchant/products"
        )
        assert result.status_code == (200 if own_empty_list else expected)
        if own_empty_list:
            assert result.json()["items"] == []
        assert "no-store" in result.headers["cache-control"]
        assert_public(result.json(), markers)
    allowed = client.get(
        f"/api/v1/catalog/merchant/products/{product}", headers=cookie(tokens["owner"])
    )
    assert allowed.status_code == 200
    assert allowed.json()["private_minimum_minor"] == FLOOR
    assert allowed.headers["cache-control"] == "no-store, private"
    assert {"cookie", "origin"} <= {
        x.strip().lower() for x in allowed.headers["vary"].split(",")
    }


@pytest.mark.parametrize("principal", ["anonymous", "owner", "buyer"])
def test_public_api_and_projection_never_return_private_catalog_fields(
    exposure, principal
):
    factory, client, product, _, _, store, tokens, markers = exposure
    headers = {} if principal == "anonymous" else cookie(tokens[principal])
    for path in [
        f"/api/v1/catalog/products/{product}",
        f"/api/v1/catalog/products?store_id={store}",
        "/api/v1/homepage/",
        f"/api/v1/store/public/{store}",
        "/api/v1/catalog/seo/products",
        "/api/v1/catalog/seo/stores",
    ]:
        result = client.get(path, headers=headers)
        assert result.status_code == 200
        assert_public(result.json(), markers)
        if principal != "anonymous":
            assert result.headers["cache-control"] == "no-store, private"
    _, document = snapshot(factory, product)
    assert document["visible"] is True
    assert_public(document, markers)


def test_poisoned_search_source_is_rehydrated_without_private_fields(
    exposure, monkeypatch
):
    factory, client, product, _, _, _, _, markers = exposure
    from api.modules.search import http

    with factory() as db:
        revision = db.get(SearchState, product).revision
        asking = db.get(CatalogProduct, product).asking_price_minor

    class PoisonedIndex:
        def __init__(self, settings):
            pass

        def search(self, *args):
            return [
                {
                    "_source": {
                        "id": str(product),
                        "revision": revision,
                        "private_minimum_minor": FLOOR,
                        "email": markers[0],
                        "asking_price_minor": 1,
                    }
                }
            ]

        def close(self):
            pass

    monkeypatch.setattr(http, "Elasticsearch", PoisonedIndex)
    result = client.get("/api/v1/search/products?q=rice")
    assert result.status_code == 200
    assert len(result.json()["items"]) == 1
    assert result.json()["items"][0]["asking_price_minor"] == asking
    assert_public(result.json(), markers)


@pytest.mark.parametrize("principal", ["buyer", "merchant"])
def test_foreign_and_missing_resources_are_indistinguishable(exposure, principal):
    factory, client, product, variant, _, _, tokens, markers = exposure
    # Unpublished resource existence is private even though published products
    # have separate public read routes.
    with factory.begin() as db:
        db.get(CatalogProduct, product).state = "draft"
    headers = cookie(tokens[principal])
    for template, ident in [
        ("/api/v1/catalog/merchant/products/{}", product),
        ("/api/v1/catalog/merchant/variants/{}/movements", variant),
    ]:
        known = client.get(template.format(ident), headers=headers)
        missing = client.get(template.format(uuid4()), headers=headers)
        assert known.status_code == missing.status_code
        assert known.status_code in {403, 404}
        assert known.json() == missing.json()
        assert_public(known.json(), markers)


@pytest.mark.parametrize("principal", ["buyer", "merchant"])
def test_valid_csrf_does_not_authorize_foreign_product_mutation(exposure, principal):
    factory, client, product, _, _, _, tokens, markers = exposure
    headers = cookie(tokens[principal])
    bootstrap = client.get("/api/v1/auth/csrf", headers=headers)
    assert bootstrap.status_code == 200
    headers.update(
        {
            "X-CSRF-Token": bootstrap.json()["csrf_token"],
            "Origin": settings.CORS_ORIGINS[0],
        }
    )
    with factory() as db:
        before = db.get(CatalogProduct, product)
        version, floor = before.version, before.private_minimum_minor
    result = client.patch(
        f"/api/v1/catalog/merchant/products/{product}",
        headers=headers,
        json={"expected_version": version, "private_minimum_minor": 1},
    )
    assert result.status_code == (403 if principal == "buyer" else 404)
    assert_public(result.json(), markers)
    with factory() as db:
        after = db.get(CatalogProduct, product)
        assert (after.version, after.private_minimum_minor) == (version, floor)

"""Merchant scope, exact allocations, buyer consent and immutable discount reviews."""

from datetime import timedelta
from uuid import UUID, uuid4
from concurrent.futures import ThreadPoolExecutor
import pytest
from pydantic import ValidationError
from fastapi import HTTPException
from verification.test_marketplace_cart import (
    buyer_cart as buyer_cart,
    chat as chat,
    catalog as catalog,
    identity as identity,
    work as work,
    body,
    checkout_body,
)
from verification.test_catalog import seeded
from verification.test_offers import price_offer, confirmation
from api.modules.offers import service as offers
from api.modules.commerce import promotions as p, service, checkout
from api.modules.commerce.promotion_schemas import UpdatePromotion
from api.modules.commerce.financial_models import CheckoutFinancialTerms
from api.v1.app.user.models.user_model import User
from api.infrastructure.jobs.models import utcnow

pytestmark = pytest.mark.integration


@pytest.fixture
def scope(request):
    return request.getfixturevalue("buyer_cart")[0]


def configure(ctx, **changes):
    with ctx[0].begin() as db:
        return p.update(
            db,
            db.get(User, ctx[1]),
            UpdatePromotion(
                **{
                    "expected_revision": 0,
                    "enabled": True,
                    "title": "Synthetic promotion",
                    "discount_minor": 15000,
                    **changes,
                }
            ),
        )


def cart(scope):
    with scope[0].begin() as db:
        return service.put_item(db, scope[2], body(scope))


def applied(scope, saved, **changes):
    promo = saved["stores"][0]["promotion"]
    return checkout_body(
        saved,
        scope[3],
        apply_promotion=True,
        expected_promotion_revision=promo["revision"],
        expected_discount_minor=promo["discount_minor"],
        **changes,
    )


def test_defaults_disabled_merchant_scope_and_strict_input(scope):
    with scope[0]() as db:
        result = p.read(db, db.get(User, scope[1]))
        assert result["revision"] == 0 and not result["terms"]["enabled"]
        with pytest.raises(HTTPException):
            p.read(db, db.get(User, scope[2]))
    for changes in [
        {"discount_minor": True},
        {"discount_minor": 1.5},
        {"scope": "selected"},
        {"product_ids": [uuid4()]},
        {"starts_at": "2026-10-01T00:00:00"},
    ]:
        with pytest.raises(ValidationError):
            UpdatePromotion(
                expected_revision=0,
                enabled=True,
                discount_minor=100,
                **{k: v for k, v in changes.items() if k != "discount_minor"},
            ) if "discount_minor" not in changes else UpdatePromotion(
                expected_revision=0, **changes
            )
    with pytest.raises(HTTPException):
        configure(scope, scope="selected", product_ids=[uuid4()])


def test_revision_and_simultaneous_updates_cannot_overwrite(scope):
    def write(amount):
        try:
            return configure(scope, discount_minor=amount)
        except HTTPException as e:
            return e.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, [1000, 2000]))
    assert len([r for r in results if isinstance(r, dict)]) == 1
    assert 409 in results
    winner = next(r for r in results if isinstance(r, dict))
    assert (
        configure(scope, discount_minor=winner["terms"]["discount_minor"])["revision"]
        == 1
    )


def test_discount_consent_financial_basis_replay_and_changed_promotion(scope):
    configure(scope)
    saved = cart(scope)
    promo = saved["stores"][0]["promotion"]
    assert promo["fee_validation"] == "pending_provider_quote"
    with scope[0].begin() as db:
        plain = checkout.prepare(db, scope[2], checkout_body(saved, scope[3]))
        assert plain["snapshot"]["promotion"] is None
        command = applied(scope, saved)
        result = checkout.prepare(db, scope[2], command)
        snapshot = result["snapshot"]
        before = sum(i["total_minor"] for i in saved["stores"][0]["items"])
        assert snapshot["merchandise_subtotal_minor"] == before - 15000
        assert snapshot["items"][0]["agreed_total_minor"] == before
        assert snapshot["items"][0]["discount_minor"] == 15000
        terms = db.get(CheckoutFinancialTerms, UUID(result["id"])).terms
        assert (
            terms["items"][0]["commission_estimate_minor"] == (before * 5 + 50) // 100
        )
        assert terms["items"][0]["paid_merchandise_minor"] == before - 15000
        assert (
            terms["provider_charges_minor"] is None
            and terms["payable_total_minor"] is None
        )
        assert not result["payment_ready"] and not result["stock_secured"]
    configure(scope, expected_revision=1, discount_minor=10000)
    with scope[0].begin() as db:
        assert checkout.prepare(db, scope[2], command) == result
        assert (
            checkout.revalidate(db, scope[2], UUID(result["id"]))["status"] == "changed"
        )
        assert checkout.read(db, scope[2], UUID(result["id"])) == result
    with pytest.raises(HTTPException):
        with scope[0].begin() as db:
            checkout.prepare(db, scope[2], applied(scope, saved))


def test_eligible_only_and_proportional_multiple_products(scope):
    first = body(scope)
    product, variant, unit = seeded(
        (scope[0], scope[1], scope[3]),
        name="Second synthetic",
        asking_price_minor=50000,
        private_minimum_minor=40000,
    )
    with scope[0].begin() as db:
        service.put_item(db, scope[2], first)
        saved = service.put_item(
            db,
            scope[2],
            body(
                scope,
                product_id=product,
                variant_id=variant,
                unit_id=unit,
                expected_revision=1,
            ),
        )
    configure(scope)
    with scope[0].begin() as db:
        saved = service.view(db, scope[2])
        result = checkout.prepare(db, scope[2], applied(scope, saved))
        shares = {
            i["product_id"]: i["discount_minor"] for i in result["snapshot"]["items"]
        }
        assert shares[str(first.product_id)] == 10000 and shares[str(product)] == 5000
    configure(scope, expected_revision=1, scope="selected", product_ids=[product])
    with scope[0].begin() as db:
        saved = service.view(db, scope[2])
        result = checkout.prepare(db, scope[2], applied(scope, saved))
        shares = {
            i["product_id"]: i["discount_minor"] for i in result["snapshot"]["items"]
        }
        assert shares[str(first.product_id)] == 0 and shares[str(product)] == 15000


def test_shortfalls_expiry_and_schedule_fail_closed(scope, monkeypatch):
    configure(scope, discount_minor=100000)
    saved = cart(scope)
    assert saved["stores"][0]["promotion"]["status"] == "unavailable"
    with pytest.raises(HTTPException):
        with scope[0].begin() as db:
            checkout.prepare(db, scope[2], applied(scope, saved))
    ends = utcnow() + timedelta(minutes=2)
    configure(scope, expected_revision=1, discount_minor=1000, ends_at=ends)
    with scope[0].begin() as db:
        saved = service.view(db, scope[2])
        result = checkout.prepare(db, scope[2], applied(scope, saved))
        assert result["expires_at"] == ends
    monkeypatch.setattr(p, "utcnow", lambda: ends)
    with scope[0]() as db:
        assert service.view(db, scope[2])["stores"][0]["promotion"] is None


def test_negotiated_deals_are_explicitly_opted_in_and_keep_agreed_basis(scope):
    with scope[0].begin() as db:
        issued, _ = price_offer(db, scope[2], scope[5])
        agreement = offers.accept(
            db,
            db.get(User, scope[2]),
            issued["id"],
            confirmation(offers.summary(db, db.get(User, scope[2]), issued["id"])),
        )
        saved = service.add_agreement(db, scope[2], UUID(agreement["id"]), 0)
    configure(scope, discount_minor=1000)
    with scope[0]() as db:
        assert service.view(db, scope[2])["stores"][0]["promotion"] is None
    configure(scope, expected_revision=1, discount_minor=1000, include_negotiated=True)
    with scope[0].begin() as db:
        saved = service.view(db, scope[2])
        result = checkout.prepare(db, scope[2], applied(scope, saved))
        line = result["snapshot"]["items"][0]
        assert line["agreed_total_minor"] == agreement["total_minor"]
        assert line["total_minor"] == agreement["total_minor"] - 1000


def test_http_promotion_cookie_csrf_and_injected_store_rejected(scope):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.modules.commerce.promotions_http import router
    from api.infrastructure.identity.http import router as auth_router
    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.infrastructure.identity import sessions
    from api.v1.database import db as database
    from api.v1.utils.config import settings

    app = FastAPI()
    app.include_router(router)
    app.include_router(auth_router)
    app.add_middleware(BrowserBoundary)

    def dependency():
        with scope[0]() as db:
            yield db

    app.dependency_overrides[database.get_db] = dependency
    with scope[0].begin() as db:
        pair = sessions.create(db, db.get(User, scope[1]), settings)
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        target = "/api/v1/commerce/promotions/merchant"
        assert client.get(target).status_code == 401
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        assert "no-store" in client.get(target).headers["cache-control"]
        value = UpdatePromotion(
            expected_revision=0, enabled=True, discount_minor=1000
        ).model_dump(mode="json")
        assert client.put(target, json=value).status_code == 403
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        assert (
            client.put(
                target,
                json={**value, "store_id": str(uuid4())},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 422
        )
        assert (
            client.put(target, json=value, headers={"X-CSRF-Token": csrf}).status_code
            == 200
        )

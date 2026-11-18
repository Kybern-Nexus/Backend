"""New voluntary deductions preserve exact money, consent and old-sale contracts."""

# ruff: noqa: F401, F811
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError

from api.modules.commerce import allocation, cancellations, refund_fees, refund_plans
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.refund_fee_models import (
    CommissionCollection,
    RefundFeeConsent,
)
from verification.test_retention_deals import (
    buyer_cart,
    catalog,
    chat,
    funded_order,
    identity,
    prepared,
    scenario,
    work,
)


@pytest.mark.parametrize(
    "collected,net", [(0, 980000), (50000, 930000), (30000, 950000)]
)
def test_ten_thousand_refund_uses_actual_collected_commission(collected, net):
    result = refund_fees.deduction(
        gross_minor=1000000,
        provider_fee_minor=20000,
        collected_commission_minor=collected,
    )
    assert result["amount_minor"] == net
    assert (
        sum(
            [
                net,
                result["retained_provider_fee_minor"],
                result["retained_commission_minor"],
            ]
        )
        == 1000000
    )


def test_new_rate_and_legacy_locked_rate_are_distinct():
    assert allocation.item_commission(900000, waiver_eligible=False) == 45000
    assert (
        allocation.item_commission(900000, waiver_eligible=False, basis_points=300)
        == 27000
    )
    assert allocation.item_commission(900000, waiver_eligible=True) == 0


@pytest.mark.parametrize(
    "gross,fee,commission", [(100, 100, 0), (100, 80, 30), (100, True, 0), (-1, 0, 0)]
)
def test_invalid_or_insufficient_refunds_need_review(gross, fee, commission):
    with pytest.raises(ValueError):
        refund_fees.deduction(
            gross_minor=gross,
            provider_fee_minor=fee,
            collected_commission_minor=commission,
        )


def test_only_disclosed_voluntary_sources_deduct():
    from types import SimpleNamespace

    order = SimpleNamespace(
        snapshot={"return_policy": {"refund_fees": {"policy": refund_fees.POLICY}}}
    )
    assert refund_fees.applies(order, "change_of_mind")
    assert refund_fees.applies(order, "undispatched_cancellation")
    assert not refund_fees.applies(order, "seller_fault")
    assert not refund_fees.applies(order, "price_reduction")
    assert not refund_fees.applies(SimpleNamespace(snapshot={}), "change_of_mind")


@pytest.mark.integration
def test_paid_quote_requires_exact_consent_and_canonical_collection(
    request, monkeypatch
):
    ctx, order_id, source_id, item_id, at = funded_order(request, fee=2000)
    monkeypatch.setattr(refund_fees, "utcnow", lambda: at + timedelta(seconds=2))
    try:
        with ctx[0].begin() as db:
            cancellations.end_wait(
                db,
                ctx[2],
                order_id,
                source_id,
                cancellations.Command(client_id=uuid4()),
                now=at + timedelta(seconds=1),
            )
            order = db.get(CheckoutOrder, order_id)
            plan = refund_plans.scope(
                db, order, "cancellation", source_id, now=at + timedelta(seconds=2)
            )
            assert plan["eligible"] and plan["retained_provider_fee_minor"] > 0
            assert plan["retained_commission_minor"] == 0
            assert not refund_fees.acknowledged(db, order, plan)
            refund_fees.consent(db, order, plan)
            refund_fees.consent(db, order, plan)
            assert refund_fees.acknowledged(db, order, plan)
            consent = db.scalar(
                select(RefundFeeConsent).where(RefundFeeConsent.order_id == order.id)
            )
            assert consent.plan == plan
            with pytest.raises(DBAPIError):
                with db.begin_nested():
                    db.execute(
                        update(RefundFeeConsent)
                        .where(RefundFeeConsent.id == consent.id)
                        .values(version=str(uuid4()))
                    )
            item = db.get(LedgerItem, item_id)
            fact = {
                "item_id": str(item.id),
                "provider": "synthetic",
                "reference": "commission-" + uuid4().hex,
                "amount_minor": item.commission_minor,
                "collected_at": at,
            }
            from api.modules.commerce.payment_models import PaymentAttempt

            fact["provider"] = db.get(PaymentAttempt, item.attempt_id).provider
            with pytest.raises(HTTPException):
                refund_fees.record_collection(db, fact)

            class VerifiedAdapter:
                def verify(self, db, fact):
                    return True

            receipt = refund_fees.record_collection(
                db, fact, authority=VerifiedAdapter()
            )
            assert (
                refund_fees.record_collection(db, fact, authority=VerifiedAdapter()).id
                == receipt.id
            )
            changed = refund_plans.scope(
                db, order, "cancellation", source_id, now=at + timedelta(seconds=2)
            )
            assert changed["version"] != plan["version"]
            assert changed["retained_commission_minor"] > 0
            assert (
                changed["effective_deduction_percent"]
                != plan["effective_deduction_percent"]
            )
            assert not refund_fees.acknowledged(db, order, changed)
            assert (
                changed["amount_minor"]
                + changed["retained_provider_fee_minor"]
                + changed["retained_commission_minor"]
                == changed["gross_minor"]
            )
    finally:
        with ctx[0].begin() as db:
            db.execute(
                delete(RefundFeeConsent).where(RefundFeeConsent.order_id == order_id)
            )
            db.execute(
                delete(CommissionCollection).where(
                    CommissionCollection.item_id == item_id
                )
            )


@pytest.mark.integration
def test_real_cookie_refund_confirmation_cannot_skip_csrf_or_change_quote(request):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.infrastructure.identity import http as auth
    from api.infrastructure.identity import sessions
    from api.modules.commerce import after_sales_http as http
    from api.v1.app.user.models.user_model import User
    from api.v1.database.db import get_db
    from api.v1.utils.config import settings

    ctx, order_id, source_id, _, at = funded_order(request, fee=2000)
    with ctx[0].begin() as db:
        cancellations.end_wait(
            db,
            ctx[2],
            order_id,
            source_id,
            cancellations.Command(client_id=uuid4()),
            now=at + timedelta(seconds=1),
        )
        plan = refund_plans.scope(
            db,
            db.get(CheckoutOrder, order_id),
            "cancellation",
            source_id,
            now=at + timedelta(seconds=2),
        )
        buyer = sessions.create(db, db.get(User, ctx[2]), settings)
        merchant = sessions.create(db, db.get(User, ctx[1]), settings)
    app = FastAPI()
    app.include_router(auth.router)
    app.include_router(http.router)

    def database():
        with ctx[0]() as db:
            yield db

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[http.resolution_limit] = lambda: None
    body = {
        "source_kind": "cancellation",
        "source_id": str(source_id),
        "version": plan["version"],
        "acknowledged": True,
    }
    path = f"/api/v1/commerce/orders/{order_id}/refunds/confirm-fees"
    try:
        with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
            cookie = sessions.cookie_names(settings)["access"]
            client.cookies.set(cookie, buyer.access)
            csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
            assert client.post(path, json=body).status_code == 403
            headers = {"X-CSRF-Token": csrf}
            assert (
                client.post(
                    path, json={**body, "version": str(uuid4())}, headers=headers
                ).status_code
                == 409
            )
            assert (
                client.post(
                    path, json={**body, "acknowledged": False}, headers=headers
                ).status_code
                == 409
            )
            response = client.post(path, json=body, headers=headers)
            assert response.status_code == 200, response.text
            assert response.headers["cache-control"] == "no-store, private"
            assert client.post(path, json=body, headers=headers).status_code == 200
            client.cookies.clear()
            client.cookies.set(cookie, merchant.access)
            csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
            assert (
                client.post(path, json=body, headers={"X-CSRF-Token": csrf}).status_code
                == 403
            )
    finally:
        with ctx[0].begin() as db:
            db.execute(
                delete(RefundFeeConsent).where(RefundFeeConsent.order_id == order_id)
            )

"""Synthetic verified adapter observations exercise real stock/payment transactions.
No provider, payment credential or HTTP success bypass is activated by these tests.
"""

# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.models import CatalogProduct, CatalogUnit, CatalogVariant
from api.modules.commerce import (
    checkout,
    orders,
    payments,
    reservations,
    retention,
    service,
)
from api.modules.commerce.models import Cart
from api.modules.commerce.payment_models import (
    OrderAgreement,
    PaymentAttempt,
    PaymentReceipt,
    PaymentRecovery,
    StockAllocation,
)
from api.modules.commerce.reservation_models import StockReservation
from api.modules.conversations import schemas as cs
from api.modules.conversations import service as conversations
from api.modules.conversations.models import NegotiationSession
from api.modules.offers import service as offers
from api.v1.app.user.models.user_model import User
from verification.test_checkout_orders import prepared
from verification.test_fulfilment import command
from verification.test_marketplace_cart import (
    body,
    buyer_cart,
    catalog,
    chat,
    identity,
    work,
)
from verification.test_offers import confirmation, price_offer

pytestmark = pytest.mark.integration


@pytest.fixture
def scenario(request):
    ctx, _, review = request.getfixturevalue("prepared")
    with ctx[0].begin() as db:
        order = orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
    return ctx, order


def quote(order, **changes):
    keys = {line["key"]: 0 for line in order["snapshot"]["items"]}
    return payments.TrustedCheckoutQuote(
        provider="synthetic_verified",
        quote_id="synthetic-quote",
        protocol="capture_then_allocate_or_recover",
        expires_at=order["expires_at"],
        provider_fees=keys,
        buyer_taxes=keys,
        seller_taxes=keys,
        **changes,
    )


def begin(ctx, order, q=None, client=None):
    with ctx[0].begin() as db:
        result = payments.create_attempt(
            db, ctx[2], UUID(order["id"]), client or uuid4(), q or quote(order)
        )
        return UUID(result["id"])


def evidence(ctx, aid, **changes):
    with ctx[0]() as db:
        attempt = db.get(PaymentAttempt, aid)
        value = {
            "provider": attempt.provider,
            "reference": attempt.reference,
            "event_id": str(uuid4()),
            "charge_id": str(aid),
            "outcome": "captured",
            "amount_minor": attempt.quote["payable_total_minor"],
            "currency": "NGN",
            "funded_at": attempt.created_at + timedelta(seconds=1),
        }
        value.update(changes)
        return payments.TrustedObservation(**value)


def observe(ctx, obs, **changes):
    with ctx[0].begin() as db:
        return payments.observe(
            db,
            obs,
            now=changes.get("now")
            or max(
                utcnow(),
                obs.funded_at + timedelta(seconds=1) if obs.funded_at else utcnow(),
            ),
        )


def test_default_policy_does_not_hold_stock_before_confirmation_and_confirms_once(
    scenario,
):
    ctx, order = scenario
    q = quote(order)
    nonce = uuid4()
    aid = begin(ctx, order, q, nonce)
    assert begin(ctx, order, q, nonce) == aid
    with ctx[0].begin() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).reserved_base == 0
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 10
        assert payments.dispatch_result(db, aid)["state"] == "pending"
    obs = evidence(ctx, aid)
    assert observe(ctx, obs)["state"] == "confirmed"
    assert observe(ctx, obs)["state"] == "confirmed"
    assert (
        observe(ctx, obs.model_copy(update={"event_id": str(uuid4())}))["state"]
        == "confirmed"
    )
    with ctx[0]() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 9
        assert db.get(CatalogVariant, body(ctx).variant_id).reserved_base == 0
        assert db.scalar(select(func.count()).select_from(StockAllocation)) == 1
        terms = db.get(PaymentAttempt, aid).settled_terms
        assert terms["commission_locked_at"] == obs.funded_at.isoformat()
        assert terms["items"][0]["commission_minor"] == 3000
        assert (
            orders.read(db, ctx[2], UUID(order["id"]))["fulfilment_authorized"] is True
        )


def test_uncertain_dispatch_blocks_cancel_retry_and_late_failure_does_not_undo_success(
    scenario,
):
    ctx, order = scenario
    aid = begin(ctx, order)
    with ctx[0].begin() as db:
        assert payments.dispatch_result(db, aid, uncertain=True)["state"] == "unknown"
    with pytest.raises(HTTPException):
        with ctx[0].begin() as db:
            orders.cancel(db, ctx[2], UUID(order["id"]))
    with pytest.raises(HTTPException):
        begin(ctx, order)
    obs = evidence(ctx, aid)
    assert observe(ctx, obs)["state"] == "confirmed"
    assert (
        observe(ctx, evidence(ctx, aid, outcome="failed", funded_at=None))["state"]
        == "confirmed"
    )
    with ctx[0]() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 9


def test_failed_attempt_can_retry_and_old_capture_does_not_fulfil_twice(scenario):
    ctx, order = scenario
    a = begin(ctx, order)
    assert (
        observe(ctx, evidence(ctx, a, outcome="failed", funded_at=None))["state"]
        == "failed"
    )
    b = begin(ctx, order)
    assert observe(ctx, evidence(ctx, a))["state"] == "confirmed"
    assert observe(ctx, evidence(ctx, b))["state"] == "refund_required"
    with ctx[0]() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 9
        assert orders.read(db, ctx[2], UUID(order["id"]))["status"] == "paid"
        assert orders.read(db, ctx[2], UUID(order["id"]))["recovery_required"]
    assert (
        observe(ctx, evidence(ctx, b, outcome="refunded", funded_at=None))["state"]
        == "refunded"
    )
    with ctx[0]() as db:
        assert orders.read(db, ctx[2], UUID(order["id"]))["status"] == "paid"


def test_two_captured_payments_for_last_unit_have_one_allocation_and_one_recovery(
    scenario,
):
    ctx, one = scenario
    with ctx[0].begin() as db:
        db.get(CatalogVariant, body(ctx).variant_id).on_hand_base = 1
        cart = service.put_item(db, ctx[2], body(ctx, expected_revision=2))
        review = checkout.prepare(db, ctx[2], command(ctx, cart))
        two = orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
    a = begin(ctx, one)
    b = begin(ctx, two)
    values = [evidence(ctx, a), evidence(ctx, b)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda obs: observe(ctx, obs), values))
    assert sorted(v["state"] for v in results) == ["confirmed", "refund_required"]
    with ctx[0]() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 0
        assert db.scalar(select(func.count()).select_from(StockAllocation)) == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(PaymentRecovery)
                .where(PaymentRecovery.kind == "refund_required")
            )
            == 1
        )


@pytest.mark.parametrize(
    "change", ["amount", "currency", "event", "late", "variant", "conversion", "buyer"]
)
def test_bad_or_late_payment_cannot_allocate_stock(scenario, change):
    ctx, order = scenario
    aid = begin(ctx, order)
    obs = evidence(ctx, aid)
    if change == "amount":
        obs = obs.model_copy(update={"amount_minor": obs.amount_minor + 1})
    if change == "currency":
        obs = obs.model_copy(update={"currency": "USD"})
    if change == "late":
        obs = obs.model_copy(
            update={"funded_at": order["expires_at"] + timedelta(seconds=1)}
        )
    if change in {"variant", "conversion", "buyer"}:
        with ctx[0].begin() as db:
            if change == "variant":
                db.get(CatalogVariant, body(ctx).variant_id).attributes = {
                    "size": "changed"
                }
            if change == "conversion":
                db.get(CatalogUnit, body(ctx).unit_id).base_units_per_unit = 2
            if change == "buyer":
                db.get(User, ctx[2]).is_active = False
    if change == "event":
        observe(ctx, obs.model_copy(update={"amount_minor": obs.amount_minor + 1}))
        with pytest.raises(HTTPException):
            observe(ctx, obs)
    else:
        assert observe(ctx, obs)["state"] in {"review", "refund_required"}
    with ctx[0]() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 10
        assert db.scalar(select(func.count()).select_from(PaymentRecovery)) == 1
        assert db.scalar(select(func.count()).select_from(StockAllocation)) == 0


def test_delay_after_deadline_honours_funding_before_deadline_if_stock_available(
    scenario,
):
    ctx, order = scenario
    aid = begin(ctx, order)
    obs = evidence(ctx, aid)
    assert (
        observe(ctx, obs, now=order["expires_at"] + timedelta(hours=1))["state"]
        == "confirmed"
    )


def test_refund_recovery_requires_verified_matching_receipt(scenario):
    ctx, order = scenario
    aid = begin(ctx, order)
    late = evidence(ctx, aid, funded_at=order["expires_at"] + timedelta(seconds=1))
    assert observe(ctx, late)["state"] == "refund_required"
    wrong = evidence(ctx, aid, outcome="refunded", funded_at=None, amount_minor=1)
    assert observe(ctx, wrong)["state"] == "refund_required"
    with ctx[0]() as db:
        assert db.get(PaymentRecovery, (aid, str(aid))).state == "open"
    assert (
        observe(ctx, evidence(ctx, aid, outcome="refunded", funded_at=None))["state"]
        == "refunded"
    )
    with ctx[0]() as db:
        assert db.get(PaymentRecovery, (aid, str(aid))).state == "resolved"
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 10
        assert orders.read(db, ctx[2], UUID(order["id"]))["status"] == "refunded"


def test_refund_before_capture_is_durable_and_never_allocates_goods(scenario):
    ctx, order = scenario
    aid = begin(ctx, order)
    assert (
        observe(ctx, evidence(ctx, aid, outcome="refunded", funded_at=None))["state"]
        == "review"
    )
    assert observe(ctx, evidence(ctx, aid))["state"] == "refunded"
    with ctx[0]() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 10


def test_new_charge_after_confirmed_creates_distinct_recoveries_not_stock_sales(
    scenario,
):
    ctx, order = scenario
    aid = begin(ctx, order)
    assert observe(ctx, evidence(ctx, aid))["state"] == "confirmed"
    for charge in ["synthetic-extra-charge-one", "synthetic-extra-charge-two"]:
        assert (
            observe(ctx, evidence(ctx, aid, charge_id=charge))["state"] == "confirmed"
        )
    with ctx[0]() as db:
        assert db.scalar(select(func.count()).select_from(PaymentRecovery)) == 2
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 9


def test_price_change_after_trusted_quote_does_not_reprice_captured_purchase(scenario):
    ctx, order = scenario
    aid = begin(ctx, order)
    with ctx[0].begin() as db:
        db.get(CatalogProduct, body(ctx).product_id).asking_price_minor = 200000
    assert observe(ctx, evidence(ctx, aid))["state"] == "confirmed"


def test_payment_and_stock_writes_roll_back_together_on_unexpected_failure(
    scenario, monkeypatch
):
    ctx, order = scenario
    aid = begin(ctx, order)
    obs = evidence(ctx, aid)
    original = payments.allocate_stock

    def fail(db, order, now):
        original(db, order, now)
        raise RuntimeError("Synthetic post-allocation failure")

    monkeypatch.setattr(payments, "allocate_stock", fail)
    with pytest.raises(RuntimeError):
        observe(ctx, obs)
    with ctx[0]() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 10
        assert db.scalar(select(func.count()).select_from(PaymentReceipt)) == 0
        assert db.scalar(select(func.count()).select_from(StockAllocation)) == 0


def test_financial_attempt_records_are_immutable_and_excluded_from_unpaid_retention(
    scenario,
):
    ctx, order = scenario
    aid = begin(ctx, order)
    observe(ctx, evidence(ctx, aid, outcome="failed", funded_at=None))
    for changes in [{"quote": {}}, {"reference": "tampered"}, {"order_id": uuid4()}]:
        with pytest.raises(DBAPIError):
            with ctx[0].begin() as db:
                db.execute(
                    update(PaymentAttempt)
                    .where(PaymentAttempt.id == aid)
                    .values(**changes)
                )
    with pytest.raises(DBAPIError):
        with ctx[0].begin() as db:
            db.execute(delete(PaymentReceipt))
    with ctx[0].begin() as db:
        retention.cleanup(
            db, now=order["expires_at"] + timedelta(days=31), dry_run=False
        )
        assert db.get(PaymentAttempt, aid) is not None
        assert (
            orders.read(db, ctx[2], UUID(order["id"]))["retention_expires_at"] is None
        )


def test_quote_requires_all_known_allocations_and_rejects_coerced_money(scenario):
    ctx, order = scenario
    q = quote(order)
    for value in [True, 1.5, -1, None]:
        with pytest.raises(ValidationError):
            payments.TrustedCheckoutQuote.model_validate(
                q.model_dump()
                | {"provider_fees": {order["snapshot"]["items"][0]["key"]: value}}
            )
    with pytest.raises(HTTPException):
        begin(ctx, order, q.model_copy(update={"provider_fees": {}}))
    with pytest.raises(HTTPException):
        begin(
            ctx,
            order,
            q.model_copy(
                update={
                    "provider_fees": {
                        line["key"]: 1000000 for line in order["snapshot"]["items"]
                    }
                }
            ),
        )


def accepted_hold(ctx):
    with ctx[0].begin() as db:
        # Remove the listed selection to prove a last-unit buyer can check out
        # exactly the stock they reserved, without exposing it to anyone else.
        cart = service.view(db, ctx[2])
        line = cart["stores"][0]["items"][0]
        service.remove_item(db, ctx[2], UUID(line["key"]), cart["revision"])
        conversations.write_policy(
            db,
            db.get(User, ctx[1]),
            cs.PolicyWrite(
                expected_version=0, rules=cs.Rules(stock_policy="agreement_reservation")
            ),
        )
        db.get(CatalogVariant, body(ctx).variant_id).on_hand_base = 1
        offer, _ = price_offer(db, ctx[2], ctx[5])
        buyer = db.get(User, ctx[2])
        summary = offers.summary(db, buyer, offer["id"])
        assert not summary["stock_secured"]
        deal = offers.accept(db, buyer, offer["id"], confirmation(summary))
        assert deal["stock_secured"]
        cart = service.add_agreement(db, ctx[2], UUID(deal["id"]), 2)
        assert cart["stores"][0]["items"][0]["availability"] == "available"
        review = checkout.prepare(db, ctx[2], command(ctx, cart))
        order = orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
        return order, deal


def test_public_acceptance_owns_last_unit_through_cart_order_and_payment(request):
    ctx, _, _ = request.getfixturevalue("prepared")
    order, deal = accepted_hold(ctx)
    assert order["stock_secured"]
    aid = begin(ctx, order)
    assert observe(ctx, evidence(ctx, aid))["state"] == "confirmed"
    with ctx[0]() as db:
        variant = db.get(CatalogVariant, body(ctx).variant_id)
        assert variant.on_hand_base == variant.reserved_base == 0
        assert (
            db.scalar(
                select(StockReservation).where(
                    StockReservation.agreement_id == UUID(deal["id"])
                )
            ).state
            == "consumed"
        )


@pytest.mark.parametrize("action", ["cancel", "expire"])
def test_order_cancel_and_expiry_release_only_its_bound_hold(request, action):
    ctx, _, _ = request.getfixturevalue("prepared")
    order, deal = accepted_hold(ctx)
    with ctx[0].begin() as db:
        if action == "cancel":
            assert orders.cancel(db, ctx[2], UUID(order["id"]))["status"] == "cancelled"
        else:
            assert orders.expire_unpaid(db, now=order["expires_at"]) == 1
        assert db.get(CatalogVariant, body(ctx).variant_id).reserved_base == 0
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 1
        assert db.scalar(
            select(StockReservation).where(
                StockReservation.agreement_id == UUID(deal["id"])
            )
        ).state in {"released", "expired"}


def test_waiver_is_evaluated_at_actual_funding_not_attempt_creation(scenario):
    from api.modules.commerce.benefit_models import MerchantActivation, WaitlistEntry

    ctx, order = scenario
    current = utcnow()
    cutoff = current + timedelta(seconds=30)
    digest = "a" * 64
    try:
        with ctx[0].begin() as db:
            db.add(
                WaitlistEntry(
                    email_digest=digest,
                    joined_at=current - timedelta(days=31),
                    source_ref="synthetic-payment-waiver",
                    claimed_by=ctx[1],
                )
            )
            db.flush()
            db.add(
                MerchantActivation(
                    merchant_id=ctx[1],
                    store_id=ctx[3],
                    activated_at=cutoff - timedelta(days=30),
                    historical_unknown=False,
                    waitlist_digest=digest,
                )
            )
        aid = begin(ctx, order)
        obs = evidence(ctx, aid, funded_at=cutoff + timedelta(seconds=1))
        assert observe(ctx, obs)["state"] == "confirmed"
        with ctx[0]() as db:
            assert (
                db.get(PaymentAttempt, aid).settled_terms["items"][0][
                    "commission_minor"
                ]
                == 3000
            )
    finally:
        with ctx[0].begin() as db:
            db.execute(
                delete(MerchantActivation).where(
                    MerchantActivation.merchant_id == ctx[1]
                )
            )
            db.execute(
                delete(WaitlistEntry).where(WaitlistEntry.email_digest == digest)
            )


def test_same_provider_charge_on_different_references_cannot_fulfil_twice(scenario):
    ctx, one = scenario
    with ctx[0].begin() as db:
        cart = service.put_item(db, ctx[2], body(ctx, expected_revision=2))
        review = checkout.prepare(db, ctx[2], command(ctx, cart))
        two = orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
    a = begin(ctx, one)
    b = begin(ctx, two)
    observations = [
        evidence(ctx, a, charge_id="canonical-synthetic-charge"),
        evidence(ctx, b, charge_id="canonical-synthetic-charge"),
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        values = list(pool.map(lambda obs: observe(ctx, obs), observations))
    assert sorted(v["state"] for v in values) == ["confirmed", "review"]
    with ctx[0]() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 9


def test_hold_expiry_before_delayed_confirmation_can_fall_back_to_available_stock(
    request,
):
    ctx, _, _ = request.getfixturevalue("prepared")
    order, deal = accepted_hold(ctx)
    aid = begin(ctx, order)
    obs = evidence(ctx, aid)
    with ctx[0].begin() as db:
        hold = db.scalar(
            select(StockReservation).where(
                StockReservation.agreement_id == UUID(deal["id"])
            )
        )
        later = hold.expires_at + timedelta(seconds=1)
        reservations.expire_due(db, now=later)
    assert observe(ctx, obs, now=later)["state"] == "confirmed"
    with ctx[0]() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 0


def test_crash_or_overdue_pending_result_is_reconciled_without_guessing_failure(
    scenario,
):
    ctx, order = scenario
    aid = begin(ctx, order)
    later = order["expires_at"] + timedelta(seconds=1)
    with ctx[0].begin() as db:
        assert payments.reconcile_due(db, now=later) == 1
        assert payments.reconcile_due(db, now=later) == 0
        assert db.get(PaymentAttempt, aid).state == "unknown"
        assert db.get(PaymentRecovery, (aid, "system:unconfirmed")).state == "open"
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 10
    assert observe(ctx, evidence(ctx, aid), now=later)["state"] == "confirmed"
    with ctx[0]() as db:
        assert db.get(PaymentRecovery, (aid, "system:unconfirmed")).state == "resolved"


def test_reconciled_failed_result_closes_uncertainty_but_never_claims_a_refund(
    scenario,
):
    ctx, order = scenario
    aid = begin(ctx, order)
    with ctx[0].begin() as db:
        payments.reconcile_due(db, now=order["expires_at"])
    assert (
        observe(ctx, evidence(ctx, aid, outcome="failed", funded_at=None))["state"]
        == "failed"
    )
    with ctx[0]() as db:
        assert db.get(PaymentRecovery, (aid, "system:unconfirmed")).state == "resolved"
        assert orders.read(db, ctx[2], UUID(order["id"]))["recovery_required"] is False


def test_legacy_writes_cannot_bypass_new_stock_and_payment_protocol():
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.v1.app.cart.resources.order_resource import router
    from api.v1.app.enums.enums import CancellationReasonEnum, PaymentStatus
    from api.v1.utils.auth2 import oauth2_schema

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[oauth2_schema] = lambda: SimpleNamespace(id=uuid4())
    with TestClient(app) as client:
        value = {
            "total_amount": 1,
            "delivery_address": "Synthetic address",
            "payment_details": {},
            "payment_status": PaymentStatus.pending.value,
            "items": [],
        }
        assert client.post("/api/v1/orders/create", json=value).status_code == 410
        ident = str(uuid4())
        assert client.delete("/api/v1/orders/" + ident).status_code == 410
        assert (
            client.put(
                "/api/v1/orders/" + ident + "/cancel",
                json={"reason": next(iter(CancellationReasonEnum)).value},
            ).status_code
            == 410
        )
        assert client.post("/api/v1/orders/" + ident + "/release").status_code == 410


def test_new_payment_after_hold_expiry_keeps_original_agreed_price(request):
    ctx, _, _ = request.getfixturevalue("prepared")
    order, deal = accepted_hold(ctx)
    assert order["expires_at"] == deal["expires_at"]
    later = deal["reservation_expires_at"] + timedelta(seconds=1)
    assert later < order["expires_at"]
    with ctx[0].begin() as db:
        assert reservations.expire_due(db, now=later)["expired"] == 1
        assert orders.expire_unpaid(db, now=later) == 0
        assert db.get(CatalogVariant, body(ctx).variant_id).reserved_base == 0
        result = payments.create_attempt(
            db, ctx[2], UUID(order["id"]), uuid4(), quote(order), now=later
        )
        aid = UUID(result["id"])
    assert (
        observe(ctx, evidence(ctx, aid), now=later + timedelta(seconds=2))["state"]
        == "confirmed"
    )


def contended_observations(ctx, values, workers=16):
    """Synchronize each wave before opening independent, bounded DB transactions."""
    from threading import Barrier

    from sqlalchemy import text

    gate = Barrier(workers)

    def run(obs):
        gate.wait(timeout=10)
        with ctx[0].begin() as db:
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
            db.execute(text("SET LOCAL statement_timeout = '10s'"))
            return payments.observe(
                db, obs, now=max(utcnow(), obs.funded_at + timedelta(seconds=1))
            )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run, value) for value in values]
        return [future.result(timeout=30) for future in futures]


def assert_balanced_payment_journals(db, order_ids, funded, allocated):
    from api.modules.commerce.ledger_models import LedgerEntry, LedgerJournal

    journals = list(
        db.scalars(select(LedgerJournal).where(LedgerJournal.order_id.in_(order_ids)))
    )
    assert sum(j.kind == "funding" for j in journals) == funded
    assert sum(j.kind == "sale_allocation" for j in journals) == allocated
    for journal in journals:
        entries = list(
            db.scalars(
                select(LedgerEntry.amount_minor).where(
                    LedgerEntry.journal_id == journal.id
                )
            )
        )
        assert journal.sealed and len(entries) >= 2
        assert sum(entries) == 0
        assert sum(value for value in entries if value > 0) == journal.amount_minor


@pytest.mark.parametrize("available", [1, 4])
def test_sixteen_captured_orders_contending_for_stock_preserve_recovery_and_ledger(
    scenario, available
):
    ctx, first = scenario
    variant_id = body(ctx).variant_id
    with ctx[0].begin() as db:
        db.get(CatalogVariant, variant_id).on_hand_base = available
    order_list = [first]
    for _ in range(15):
        with ctx[0].begin() as db:
            revision = db.get(Cart, ctx[2]).revision
            saved = service.put_item(db, ctx[2], body(ctx, expected_revision=revision))
            review = checkout.prepare(db, ctx[2], command(ctx, saved))
            order_list.append(
                orders.submit(
                    db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
                )
            )
    attempts = [begin(ctx, order) for order in order_list]
    observations = [evidence(ctx, aid) for aid in attempts]
    results = contended_observations(ctx, observations)
    assert sum(r["state"] == "confirmed" for r in results) == available
    assert sum(r["state"] == "refund_required" for r in results) == 16 - available
    ids = [UUID(order["id"]) for order in order_list]
    with ctx[0]() as db:
        variant = db.get(CatalogVariant, variant_id)
        assert variant.on_hand_base == 0 and variant.reserved_base == 0
        allocations = list(
            db.scalars(select(StockAllocation).where(StockAllocation.order_id.in_(ids)))
        )
        assert len(allocations) == available
        assert sum(row.quantity_base for row in allocations) == available
        recoveries = list(
            db.scalars(
                select(PaymentRecovery).where(PaymentRecovery.attempt_id.in_(attempts))
            )
        )
        assert len(recoveries) == 16 - available
        assert all(
            row.kind == "refund_required" and row.state == "open" for row in recoveries
        )
        expected_recovery = sum(
            obs.amount_minor
            for obs, result in zip(observations, results, strict=True)
            if result["state"] == "refund_required"
        )
        assert sum(row.amount_minor for row in recoveries) == expected_recovery
        assert_balanced_payment_journals(db, ids, funded=16, allocated=available)


def test_thirty_two_duplicate_capture_notifications_allocate_and_account_once(scenario):
    ctx, order = scenario
    attempt_id = begin(ctx, order)
    original = evidence(ctx, attempt_id)
    observations = [
        original.model_copy(update={"event_id": str(uuid4())}) for _ in range(32)
    ]
    results = contended_observations(ctx, observations)
    assert all(result["state"] == "confirmed" for result in results)
    order_id = UUID(order["id"])
    with ctx[0]() as db:
        variant = db.get(CatalogVariant, body(ctx).variant_id)
        assert variant.on_hand_base == 9 and variant.reserved_base == 0
        assert (
            db.scalar(
                select(func.count())
                .select_from(StockAllocation)
                .where(StockAllocation.order_id == order_id)
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(PaymentRecovery)
                .where(PaymentRecovery.attempt_id == attempt_id)
            )
            == 0
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(PaymentReceipt)
                .where(PaymentReceipt.attempt_id == attempt_id)
            )
            == 32
        )
        assert_balanced_payment_journals(db, [order_id], funded=1, allocated=1)

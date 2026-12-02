"""Current item/quantity coverage plus exact provider facts are both mandatory."""

# ruff: noqa: F401
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select, func, update
from sqlalchemy.exc import DBAPIError
from api.modules.commerce import item_release as release, ledger
from api.modules.commerce.execution_models import ItemRelease, ItemReleaseReceipt
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from verification.test_receipt_confirmation import (
    received as received,
    confirm,
    selection,
)
from verification.test_fulfilment_lifecycle import (
    funded as funded,
    scenario as scenario,
    prepared as prepared,
    buyer_cart as buyer_cart,
    chat as chat,
    catalog as catalog,
    identity as identity,
    work as work,
)

pytestmark = pytest.mark.integration


class Source:
    def __init__(self, scope, conf="0", due="1"):
        self.scope = scope
        self.conf = Decimal(conf)
        self.due = Decimal(due)
        self.version = uuid4()
        self.observed_at = scope.handed_at + timedelta(seconds=1)

    def read(self, db, item, *, now):
        return release.Coverage(
            item_id=item.id,
            store_id=self.scope.ctx[3],
            version=self.version,
            observed_at=self.observed_at,
            confirmed_releasable=self.conf,
            deadline_releasable=self.due,
            complete=True,
        )


def fact(scope, source, qty="1", *, at=None, **changes):
    with scope.ctx[0]() as db:
        item = db.get(LedgerItem, scope.item_id)
        old = release.latest(db, item.id)
        amount = release.cumulative_money(item, Decimal(qty)) - (
            old.cumulative_minor if old else 0
        )
        provider = db.get(release.shipments.PaymentAttempt, item.attempt_id).provider
    return release.TrustedRelease(
        **(
            {
                "provider": provider,
                "event_id": str(uuid4()),
                "operation_id": str(uuid4()),
                "item_id": scope.item_id,
                "coverage_version": source.version,
                "cumulative_quantity": qty,
                "amount_minor": amount,
                "observed_at": at or scope.handed_at + timedelta(seconds=2),
            }
            | changes
        )
    )


def apply(scope, approval, source=None, *, now=None):
    with scope.ctx[0].begin() as db:
        row = release.apply(
            db, approval, source, now=now or scope.handed_at + timedelta(seconds=5)
        )
        return row.id


def balances(scope):
    with scope.ctx[0]() as db:
        return ledger.item_balances(db, scope.item_id)


def test_default_missing_coverage_never_makes_confirmed_funds_available(received):
    scope = received
    confirm(scope, selection(scope.item_id, "1"))
    source = Source(scope, "1")
    before = balances(scope)
    with pytest.raises(HTTPException):
        apply(scope, fact(scope, source))
    assert balances(scope) == before
    with scope.ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ItemRelease)
                .where(ItemRelease.item_id == scope.item_id)
            )
            == 0
        )


def test_partial_coverage_limits_release_to_undisputed_quantity(received):
    scope = received
    confirm(scope, selection(scope.item_id, "1"))
    source = Source(scope, "0.5", "0.5")
    with pytest.raises(HTTPException):
        apply(scope, fact(scope, source), source)
    apply(scope, fact(scope, source, "0.5"), source)
    with scope.ctx[0]() as db:
        item = db.get(LedgerItem, scope.item_id)
        assert balances(scope)["seller_available"] == release.cumulative_money(
            item, Decimal("0.5")
        )
        assert (
            balances(scope)["seller_held"] + balances(scope)["seller_available"]
            == item.seller_net_minor
        )


def test_cumulative_rounding_conserves_every_kobo_and_operation_alias_replays_once(
    received,
):
    scope = received
    confirm(scope, selection(scope.item_id, "1"))
    source = Source(scope, "1")
    for qty in ["0.333333", "0.666666", "1"]:
        approval = fact(scope, source, qty)
        first = apply(scope, approval, source)
        assert apply(scope, approval) == first
        alias = approval.model_copy(update={"event_id": str(uuid4())})
        assert apply(scope, alias) == first
    with scope.ctx[0]() as db:
        item = db.get(LedgerItem, scope.item_id)
        rows = list(
            db.scalars(select(ItemRelease).where(ItemRelease.item_id == scope.item_id))
        )
        assert sum(row.amount_minor for row in rows) == item.seller_net_minor
        assert (
            len(rows) == 3
            and balances(scope)["seller_available"] == item.seller_net_minor
        )
        assert balances(scope)["seller_held"] == 0
        from api.modules.commerce.shipments import merchant_record

        assert merchant_record(db, db.get(CheckoutOrder, scope.ident))["funds_released"]
        assert (
            db.scalar(
                select(func.count())
                .select_from(ItemReleaseReceipt)
                .join(ItemRelease)
                .where(ItemRelease.item_id == scope.item_id)
            )
            == 6
        )


def test_current_coverage_version_and_provider_binding_are_required(received):
    scope = received
    confirm(scope, selection(scope.item_id, "1"))
    source = Source(scope, "1")
    approval = fact(scope, source)
    source.version = uuid4()
    with pytest.raises(HTTPException):
        apply(scope, approval, source)
    with pytest.raises(HTTPException):
        apply(scope, fact(scope, source, provider="wrong_provider"), source)
    with pytest.raises(HTTPException):
        apply(scope, fact(scope, source, amount_minor=1), source)
    assert balances(scope)["seller_available"] == 0


def test_deadline_release_requires_full_elapsed_window_even_without_receipt(received):
    scope = received
    source = Source(scope, "0", "1")
    with pytest.raises(HTTPException):
        apply(scope, fact(scope, source), source)
    due = scope.handed_at + timedelta(days=3)
    with pytest.raises(HTTPException):
        apply(
            scope, fact(scope, source, at=due - timedelta(seconds=1)), source, now=due
        )
    apply(scope, fact(scope, source, at=due), source, now=due)
    assert balances(scope)["seller_held"] == 0


def test_provider_event_identity_cannot_be_reused_and_release_evidence_is_immutable(
    received,
):
    scope = received
    confirm(scope, selection(scope.item_id, "1"))
    source = Source(scope, "1")
    approval = fact(scope, source)
    apply(scope, approval, source)
    with pytest.raises(HTTPException):
        apply(scope, approval.model_copy(update={"amount_minor": 1}), source)
    with pytest.raises(DBAPIError):
        with scope.ctx[0].begin() as db:
            db.execute(
                update(ItemRelease)
                .where(ItemRelease.item_id == scope.item_id)
                .values(amount_minor=1)
            )


def test_old_approval_cannot_use_auto_eligibility_that_matured_later(received):
    scope = received
    confirm(scope, selection(scope.item_id, "0.5"))
    # Confirmed half is held; only the other, unconfirmed half can auto-release.
    source = Source(scope, "0", "0.5")
    approval = fact(scope, source, "0.5", at=scope.handed_at + timedelta(seconds=2))
    with pytest.raises(HTTPException):
        apply(scope, approval, source, now=scope.handed_at + timedelta(days=3))
    assert balances(scope)["seller_available"] == 0


def test_release_requires_item_membership_in_the_actual_handover(received, monkeypatch):
    from types import SimpleNamespace

    scope = received
    confirm(scope, selection(scope.item_id, "1"))
    source = Source(scope, "1")
    with scope.ctx[0]() as db:
        proof = release.receipts.handover(db, scope.ident)
    missing = SimpleNamespace(
        id=proof.id, occurred_at=proof.occurred_at, data={"item_ids": []}
    )
    monkeypatch.setattr(release.receipts, "handover", lambda db, order_id: missing)
    with pytest.raises(HTTPException):
        apply(scope, fact(scope, source), source)
    assert balances(scope)["seller_available"] == 0


@pytest.mark.parametrize("confirmed_quantity", ["0", "0.5", "1"])
def test_payluk_old_deadline_never_substitutes_for_buyer_confirmation(received, monkeypatch, confirmed_quantity):
    from types import SimpleNamespace
    from api.modules.commerce.payment_models import PaymentAttempt
    from api.modules.commerce import release_orchestration

    scope = received
    if confirmed_quantity != "0":
        confirm(scope, selection(scope.item_id, confirmed_quantity))
    source = Source(scope, confirmed_quantity, "1")
    # Keep all persisted delivery, receipt, coverage and financial state real;
    # select the Payluk-specific policy without rewriting a sealed paid attempt.
    at = scope.handed_at + timedelta(days=30)
    with scope.ctx[0].begin() as db:
        original_get = db.get
        def get(model, ident, *args, **kwargs):
            if model is PaymentAttempt:
                return SimpleNamespace(provider="payluk")
            return original_get(model, ident, *args, **kwargs)
        monkeypatch.setattr(db, "get", get)
        order = db.get(CheckoutOrder, scope.ident)
        item = db.get(LedgerItem, scope.item_id)
        plan = release.assess(db, order, item, source, now=at)
        assert Decimal(plan["cumulative_quantity"]) == Decimal(confirmed_quantity)
        assert balances(scope)["seller_available"] == 0
        if confirmed_quantity == "0":
            assert "no_additional_release_quantity" in plan["blockers"]
            assert release_orchestration.prepare(db, item.id, source, now=at) is None


@pytest.mark.parametrize("old_event", [False, True])
def test_payluk_handover_never_schedules_or_consumes_the_legacy_release_clock(received, monkeypatch, old_event):
    from types import SimpleNamespace
    from api.modules.commerce import receipts, shipment_lifecycle
    from api.modules.commerce.shipment_models import OrderFulfilment
    from api.modules.commerce.receipt_models import ReleaseReview

    scope = received
    with scope.ctx[0].begin() as db:
        order = db.get(CheckoutOrder, scope.ident)
        proof = receipts.handover(db, order.id)
        # A legacy event already exists in this fixture. Treat this paid order
        # as Payluk without modifying immutable synthetic payment records.
        monkeypatch.setattr(receipts, "uses_provider_release_request", lambda *_: True)
        assert receipts.schedule_handover(db, proof) is None
        row = db.get(OrderFulfilment, order.id)
        tracking = shipment_lifecycle.snapshot(db, order, row, now=scope.handed_at)
        assert tracking["confirmation_due_at"] is None
        assert tracking["release_clock_started"] is False
        assert tracking["handover_verified"] is True
        if old_event:
            event = SimpleNamespace(refs={"order_id":str(order.id),"handover_id":str(proof.id)})
            receipts.review_deadline(db, event, now=scope.handed_at+timedelta(days=30))
            assert db.scalar(select(func.count()).select_from(ReleaseReview).where(ReleaseReview.order_id==order.id,ReleaseReview.cause=="deadline")) == 0
        assert balances(scope)["seller_available"] == 0

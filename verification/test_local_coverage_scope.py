"""Local eligibility and exact final packing remain independent of financial execution."""

# ruff: noqa: F401
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from api.modules.commerce import (
    cancellations,
    shipments,
    shipment_lifecycle,
    receipts,
    disputes,
    fulfilment_scope,
)
from api.modules.commerce.coverage import LocalCoverage
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.ledger_models import LedgerItem
from api.v1.app.user.models.user_model import User
from verification.test_item_disputes import (
    funded_fixture,
    paid_dispute_scope,
    buyer_cart,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
    opening,
    open_dispute,
    balances,
)

pytestmark = pytest.mark.integration


def cancel(scope, qty="0.25", mode="cancel_now", at=None):
    with scope[0][0].begin() as db:
        return cancellations.request(
            db,
            scope[0][2],
            UUID(scope[1]["id"]),
            cancellations.Request(
                client_id=uuid4(),
                mode=mode,
                reason="Synthetic partial cancellation",
                items=[{"item_id": scope[4], "quantity": qty}],
            ),
            now=at or scope[3].funded_at + timedelta(seconds=1),
        )


def pack(scope, at=None):
    with scope[0][0].begin() as db:
        order = db.get(CheckoutOrder, UUID(scope[1]["id"]))
        tracked = shipments.view(
            db, order, now=at or scope[3].funded_at + timedelta(seconds=2)
        )
        return shipments.advance(
            db,
            db.get(User, scope[0][1]),
            order.id,
            shipments.Packing(
                client_id=uuid4(),
                expected_revision=tracked["revision"],
                expected_scope_version=tracked["scope_version"],
                selection_checked=True,
                packed=True,
            ),
            now=at or scope[3].funded_at + timedelta(seconds=2),
        )


def lifecycle(scope, kind, *, merchant=False, code=None, at=None):
    with scope[0][0].begin() as db:
        order = db.get(CheckoutOrder, UUID(scope[1]["id"]))
        now = at or scope[3].funded_at + timedelta(seconds=3)
        tracked = shipments.view(db, order, now=now)
        body = {
            "client_id": uuid4(),
            "expected_revision": tracked["lifecycle_revision"],
            "expected_scope_version": tracked["scope_version"],
        }
        cls = shipment_lifecycle.Command
        if code:
            body["code"] = code
            cls = shipment_lifecycle.Handover
        return shipment_lifecycle.perform(
            db,
            db.get(User, scope[0][1] if merchant else scope[0][2]),
            order.id,
            kind,
            cls(**body),
            merchant=merchant,
            now=now,
        )


def test_final_partial_cancel_hands_over_only_remaining_goods(funded, monkeypatch):
    before = balances(funded)
    cancel(funded)
    tracked = pack(funded)
    assert not tracked["cancellation_summary"]["dispatch_paused"]
    assert tracked["eligible_items"][0]["quantity"] == "0.75"
    lifecycle(funded, "ready", merchant=True)
    lifecycle(funded, "notice")
    issued = lifecycle(funded, "code")
    lifecycle(funded, "handover", merchant=True, code=issued["code"])
    with funded[0][0]() as db:
        proof = receipts.handover(db, UUID(funded[1]["id"]))
        assert proof.data["item_quantities"] == {str(funded[4]): "0.75"}
        item = db.get(LedgerItem, funded[4])
        assert receipts.remaining(db, item) == Decimal("0.75")
        cover = LocalCoverage().read(
            db, item, now=proof.occurred_at + timedelta(seconds=1)
        )
        assert cover.complete and cover.deadline_releasable == Decimal("0.75")
    assert balances(funded) == before
    monkeypatch.setattr(cancellations, "held_quantity", lambda db, item: Decimal(0))
    with funded[0][0]() as db:
        frozen = fulfilment_scope.plan(db, db.get(CheckoutOrder, UUID(funded[1]["id"])))
        assert frozen["item_quantities"] == {str(funded[4]): "0.75"}


def test_scope_change_requires_repacking_and_old_token_is_rejected(funded):
    tracked = pack(funded, at=funded[3].funded_at + timedelta(seconds=1))
    cancel(funded, at=funded[3].funded_at + timedelta(seconds=2))
    with funded[0][0]() as db:
        current = shipments.view(
            db,
            db.get(CheckoutOrder, UUID(funded[1]["id"])),
            now=funded[3].funded_at + timedelta(seconds=3),
        )
        assert current["packing_scope_changed"] and current["actions"] == ["pack"]
    with pytest.raises(HTTPException):
        lifecycle(
            funded,
            "ready",
            merchant=True,
            at=funded[3].funded_at + timedelta(seconds=3),
        )
    refreshed = pack(funded, at=funded[3].funded_at + timedelta(seconds=4))
    assert not refreshed["packing_scope_changed"]
    assert refreshed["scope_version"] != tracked["scope_version"]


def test_waiting_offer_cannot_require_an_undefined_second_shipment(funded):
    cancel(funded, mode="wait_for_seller")
    tracked = pack(funded)
    assert tracked["dispatch_waiting_for_decision"]
    with pytest.raises(HTTPException):
        lifecycle(funded, "ready", merchant=True)


def test_local_coverage_changes_on_case_evidence_without_releasing_case_hold(funded):
    case = open_dispute(funded, opening(funded[4], "0.25"))
    with funded[0][0].begin() as db:
        item = db.get(LedgerItem, funded[4])
        at = case["opened_at"] + timedelta(seconds=1)
        first = LocalCoverage().read(db, item, now=at)
        assert first.complete and first.deadline_releasable == Decimal("0.75")
        disputes.statement(
            db,
            db.get(User, funded[0][2]),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            disputes.Statement(
                client_id=uuid4(), text="New authoritative case context"
            ),
            now=at,
        )
        after = LocalCoverage().read(db, item, now=at)
        assert (
            first.version != after.version
            and after.deadline_releasable == first.deadline_releasable
        )


def test_confirmation_after_hold_can_release_unaffected_quantity(funded):
    case = open_dispute(funded, opening(funded[4], "0.25"))
    at = case["opened_at"] + timedelta(seconds=1)
    pack(funded, at=at)
    lifecycle(funded, "ready", merchant=True, at=at)
    lifecycle(funded, "notice", at=at)
    issued = lifecycle(funded, "code", at=at)
    lifecycle(funded, "handover", merchant=True, code=issued["code"], at=at)
    with funded[0][0].begin() as db:
        receipts.confirm(
            db,
            funded[0][2],
            UUID(funded[1]["id"]),
            receipts.Confirm(
                client_id=uuid4(), items=[{"item_id": funded[4], "quantity": "0.75"}]
            ),
            now=at + timedelta(seconds=1),
        )
        coverage = LocalCoverage().read(
            db, db.get(LedgerItem, funded[4]), now=at + timedelta(seconds=2)
        )
        assert coverage.complete and coverage.confirmed_releasable == Decimal("0.75")
        assert disputes.held_quantity(db, funded[4]) == Decimal("0.25")


from verification.test_receipt_confirmation import (
    received as received,
    confirm,
    selection,
)


def test_real_local_coverage_approves_only_unheld_proceeds_with_trusted_fact(received):
    from api.modules.commerce import item_release, ledger
    from api.modules.commerce.payment_models import PaymentAttempt

    scope = received
    at = scope.handed_at + timedelta(seconds=1)
    with scope.ctx[0].begin() as db:
        disputes.open_case(
            db, scope.ctx[2], scope.ident, opening(scope.item_id, "0.25"), now=at
        )
    confirm(scope, selection(scope.item_id, "0.75"), now=at + timedelta(seconds=1))
    with scope.ctx[0].begin() as db:
        item = db.get(LedgerItem, scope.item_id)
        now = at + timedelta(seconds=2)
        coverage = LocalCoverage().read(db, item, now=now)
        amount = item_release.eligible_money(db, item, Decimal("0.75"))
        provider = db.get(PaymentAttempt, item.attempt_id).provider
        fact = item_release.TrustedRelease(
            provider=provider,
            event_id=str(uuid4()),
            operation_id=str(uuid4()),
            item_id=item.id,
            coverage_version=coverage.version,
            cumulative_quantity="0.75",
            amount_minor=amount,
            observed_at=now,
        )
        result = item_release.apply(db, fact, LocalCoverage(), now=now)
        actual = ledger.item_balances(db, item.id)
        assert result.cumulative_quantity == Decimal("0.75")
        assert actual["seller_available"] == amount and actual["seller_disputed"] > 0
        assert (
            actual["seller_available"] + actual["seller_disputed"]
            == item.seller_net_minor
        )


def test_new_case_evidence_invalidates_a_previous_local_approval_before_money_moves(
    received,
):
    from api.modules.commerce import item_release, ledger
    from api.modules.commerce.payment_models import PaymentAttempt

    scope = received
    at = scope.handed_at + timedelta(seconds=1)
    confirm(scope, selection(scope.item_id, "1"), now=at)
    with scope.ctx[0]() as db:
        item = db.get(LedgerItem, scope.item_id)
        before = LocalCoverage().read(db, item, now=at)
        fact = item_release.TrustedRelease(
            provider=db.get(PaymentAttempt, item.attempt_id).provider,
            event_id=str(uuid4()),
            operation_id=str(uuid4()),
            item_id=item.id,
            coverage_version=before.version,
            cumulative_quantity="1",
            amount_minor=item.seller_net_minor,
            observed_at=at + timedelta(seconds=2),
        )
    with scope.ctx[0].begin() as db:
        disputes.open_case(
            db,
            scope.ctx[2],
            scope.ident,
            opening(scope.item_id, "0.25"),
            now=at + timedelta(seconds=1),
        )
    with scope.ctx[0]() as db:
        held = ledger.item_balances(db, scope.item_id)
    with pytest.raises(HTTPException), scope.ctx[0].begin() as db:
        item_release.apply(db, fact, LocalCoverage(), now=at + timedelta(seconds=2))
    with scope.ctx[0]() as db:
        assert ledger.item_balances(db, scope.item_id) == held


@pytest.mark.parametrize("operation", ["update", "delete"])
def test_packing_scope_is_immutable(funded, operation):
    from sqlalchemy import update, delete
    from sqlalchemy.exc import DBAPIError
    from api.modules.commerce.packing_models import PackingScope

    pack(funded)
    with pytest.raises(DBAPIError), funded[0][0].begin() as db:
        query = (
            delete(PackingScope)
            if operation == "delete"
            else update(PackingScope).values(quantities={})
        )
        db.execute(query.where(PackingScope.order_id == UUID(funded[1]["id"])))


def test_old_scope_token_cannot_authorize_changed_packing(funded):
    with funded[0][0]() as db:
        old = shipments.view(db, db.get(CheckoutOrder, UUID(funded[1]["id"])))
    cancel(funded)
    with pytest.raises(HTTPException), funded[0][0].begin() as db:
        shipments.advance(
            db,
            db.get(User, funded[0][1]),
            UUID(funded[1]["id"]),
            shipments.Packing(
                client_id=uuid4(),
                expected_revision=0,
                expected_scope_version=old["scope_version"],
                selection_checked=True,
                packed=True,
            ),
            now=funded[3].funded_at + timedelta(seconds=2),
        )


def test_concurrent_cancel_and_original_pack_cannot_authorize_wrong_handover(funded):
    from concurrent.futures import ThreadPoolExecutor

    with funded[0][0]() as db:
        old = shipments.view(db, db.get(CheckoutOrder, UUID(funded[1]["id"])))
    at = funded[3].funded_at + timedelta(seconds=2)

    def original_pack():
        try:
            with funded[0][0].begin() as db:
                shipments.advance(
                    db,
                    db.get(User, funded[0][1]),
                    UUID(funded[1]["id"]),
                    shipments.Packing(
                        client_id=uuid4(),
                        expected_revision=0,
                        expected_scope_version=old["scope_version"],
                        selection_checked=True,
                        packed=True,
                    ),
                    now=at,
                )
            return "packed"
        except HTTPException:
            return "scope_changed"

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(original_pack)
        b = pool.submit(cancel, funded, at=at)
        assert a.result() in ("packed", "scope_changed")
        b.result()
    with pytest.raises(HTTPException):
        lifecycle(funded, "ready", merchant=True, at=at + timedelta(seconds=1))
    current = pack(funded, at=at + timedelta(seconds=2))
    assert current["eligible_items"][0]["quantity"] == "0.75"


def test_release_deadline_changes_local_version_and_causal_anchor(received):
    scope = received
    with scope.ctx[0]() as db:
        item = db.get(LedgerItem, scope.item_id)
        early = LocalCoverage().read(
            db, item, now=scope.handed_at + timedelta(seconds=1)
        )
        assert (
            early.version
            == LocalCoverage()
            .read(db, item, now=scope.handed_at + timedelta(seconds=1))
            .version
        )
        due = LocalCoverage().read(db, item, now=scope.handed_at + timedelta(days=3))
        assert (
            early.version != due.version
            and due.observed_at == scope.handed_at + timedelta(days=3)
        )


def test_changed_local_scope_requeues_fresh_intent_before_any_provider_call(received):
    import asyncio
    from api.modules.commerce import release_orchestration as orchestration
    from api.modules.commerce.orchestration_models import ReleaseIntent
    from api.infrastructure.jobs import service as jobs
    from api.infrastructure.jobs.models import OutboxEvent

    scope = received
    at = scope.handed_at + timedelta(seconds=1)
    confirm(scope, selection(scope.item_id, "1"), now=at)
    with scope.ctx[0]() as db:
        original = db.scalar(
            select(ReleaseIntent).where(ReleaseIntent.item_id == scope.item_id)
        )
        assert original
        old_id, provider = original.id, original.provider
        event_id = db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "commerce.release.execute",
                OutboxEvent.refs["intent_id"].astext == str(old_id),
            )
        )
    with scope.ctx[0].begin() as db:
        disputes.open_case(
            db,
            scope.ctx[2],
            scope.ident,
            opening(scope.item_id, "0.25"),
            now=at + timedelta(seconds=1),
        )
    assert (
        jobs.consume(
            scope.ctx[0],
            event_id,
            {"commerce.release.execute": orchestration.accept_event},
            now=at + timedelta(seconds=2),
        )
        == "completed"
    )

    class NeverCall:
        async def submit(self, *args):
            raise AssertionError("Stale submission must never reach provider")

        async def lookup(self, *args):
            raise AssertionError("Unsubmitted intent must not look up")

    adapter = NeverCall()
    adapter.provider = provider
    assert (
        asyncio.run(
            orchestration.process_event(
                scope.ctx[0],
                event_id,
                adapters={provider: adapter},
                source=LocalCoverage(),
                now=at + timedelta(seconds=2),
            )
        )
        == "cancelled"
    )
    with scope.ctx[0]() as db:
        fresh = db.scalar(
            select(ReleaseIntent).where(
                ReleaseIntent.item_id == scope.item_id,
                ReleaseIntent.state == "prepared",
            )
        )
        assert (
            fresh
            and fresh.id != old_id
            and fresh.cumulative_quantity == Decimal("0.75")
        )


def test_old_handover_code_cannot_verify_a_changed_packing_scope(funded):
    base = funded[3].funded_at
    pack(funded, at=base + timedelta(seconds=1))
    lifecycle(funded, "ready", merchant=True, at=base + timedelta(seconds=2))
    lifecycle(funded, "notice", at=base + timedelta(seconds=2))
    old = lifecycle(funded, "code", at=base + timedelta(seconds=2))
    cancel(funded, at=base + timedelta(seconds=3))
    pack(funded, at=base + timedelta(seconds=4))
    with pytest.raises(HTTPException):
        lifecycle(funded, "code", at=base + timedelta(seconds=3))
    rejected = lifecycle(
        funded,
        "handover",
        merchant=True,
        code=old["code"],
        at=base + timedelta(seconds=5),
    )
    assert rejected["status"] == 400
    fresh = lifecycle(funded, "code", at=base + timedelta(seconds=6))
    lifecycle(
        funded,
        "handover",
        merchant=True,
        code=fresh["code"],
        at=base + timedelta(seconds=7),
    )
    with funded[0][0]() as db:
        proof = receipts.handover(db, UUID(funded[1]["id"]))
        assert proof.data["item_quantities"] == {str(funded[4]): "0.75"}


def test_disputed_money_does_not_silently_remove_remaining_physical_goods(funded):
    cancel(funded)
    with funded[0][0].begin() as db:
        disputes.open_case(
            db,
            funded[0][2],
            UUID(funded[1]["id"]),
            opening(funded[4], "0.75"),
            now=funded[3].funded_at + timedelta(seconds=2),
        )
    packed = pack(funded, at=funded[3].funded_at + timedelta(seconds=3))
    assert packed["eligible_items"][0]["quantity"] == "0.75"
    assert not packed["cancellation_summary"]["packing_paused"]
    assert not packed["cancellation_summary"]["dispatch_paused"]

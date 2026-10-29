"""Private item disputes hold exact proceeds without deciding refunds or releases."""

# Shared fixtures register the isolated paid commerce dependency chain.
# ruff: noqa: F401
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from api.modules.commerce.dispute_models import DisputeCase, DisputeEntry, DisputeItem
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select

from api.infrastructure.jobs.models import PersistedDeadline
from api.modules.commerce import cancellations, disputes, ledger, orders
from api.modules.commerce.ledger_models import LedgerEntry, LedgerItem
from api.v1.app.user.models.user_model import User
from verification.test_order_fulfilment import (
    buyer_cart,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
)
from verification.test_order_fulfilment import funded as funded_fixture

pytestmark = pytest.mark.integration


@pytest.fixture(name="funded")
def paid_dispute_scope(request):
    return request.getfixturevalue("funded_fixture")


def opening(item_id, quantity="0.5", *, client_id=None):
    return disputes.OpenCase(
        client_id=client_id or uuid4(),
        items=[{"item_id": item_id, "quantity": quantity}],
        reason="damaged",
        detail="PRIVATE_DISPUTE_DETAIL: package arrived damaged",
    )


def open_dispute(scope, body=None, *, buyer_id=None, now=None):
    ctx, order, _, observation, item_id = scope
    with ctx[0].begin() as db:
        return disputes.open_case(
            db,
            buyer_id or ctx[2],
            UUID(order["id"]),
            body or opening(item_id),
            now=now or observation.funded_at + timedelta(seconds=1),
        )


def balances(scope):
    with scope[0][0]() as db:
        return ledger.item_balances(db, scope[4])


def move(scope, amount, source, target, authority):
    """Synthetic trusted authority only, never a public proceeds release path."""
    ctx, _, _, observation, item_id = scope
    with ctx[0].begin() as db:
        ledger.transfer(
            db,
            ctx[3],
            item_id,
            ledger.ProceedsTransfer(
                operation_id=uuid4(),
                authority_id=str(uuid4()),
                authority_kind=authority,
                source=source,
                target=target,
                amount_minor=amount,
            ),
            now=observation.funded_at + timedelta(microseconds=1),
        )


def test_open_holds_exact_quantity_with_private_finite_response_and_replay(funded):
    ctx, _order, _, observation, item_id = funded
    before = balances(funded)
    body = opening(item_id)
    opened = open_dispute(funded, body)
    assert opened["state"] == "open"
    assert opened["escalation_due_at"] == observation.funded_at + timedelta(
        seconds=1, hours=48
    )
    assert not opened["financial_review_required"]
    assert opened["items"][0]["item_id"] == str(item_id)
    assert opened["items"][0]["quantity"] == "0.5"
    assert "seller_net_minor" not in json.dumps(opened, default=str)
    assert "commission_minor" not in json.dumps(opened, default=str)
    assert "fee_minor" not in json.dumps(opened, default=str)
    after = balances(funded)
    with ctx[0]() as db:
        item = db.get(LedgerItem, item_id)
        from api.modules.commerce.item_release import cumulative_money

        held = cumulative_money(item, item.quantity / 2)
        assert disputes.held_quantity(db, item_id) == item.quantity / 2
        relevant_journals = select(LedgerEntry.journal_id).where(
            LedgerEntry.item_id == item_id
        )
        assert not list(
            db.execute(
                select(LedgerEntry.journal_id)
                .where(LedgerEntry.journal_id.in_(relevant_journals))
                .group_by(LedgerEntry.journal_id)
                .having(func.sum(LedgerEntry.amount_minor) != 0)
            )
        )
        events = list(
            db.scalars(
                select(PersistedDeadline).where(
                    PersistedDeadline.event_type == "commerce.dispute.escalate",
                    PersistedDeadline.refs["case_id"].astext == opened["id"],
                )
            )
        )
        assert len(events) == 1 and events[0].due_at == opened["escalation_due_at"]
    assert after["seller_disputed"] == held
    assert after["seller_held"] == before["seller_held"] - held
    assert (
        open_dispute(funded, body, now=observation.funded_at + timedelta(days=3))["id"]
        == opened["id"]
    )
    assert balances(funded) == after


def test_changed_command_and_overlapping_quantity_never_double_hold(funded):
    body = opening(funded[4])
    open_dispute(funded, body)
    after = balances(funded)
    with pytest.raises(HTTPException) as changed:
        open_dispute(
            funded, body.model_copy(update={"detail": "Changed problem details"})
        )
    assert changed.value.status_code == 409
    with pytest.raises(HTTPException):
        open_dispute(funded, opening(funded[4], "0.75"))
    assert balances(funded) == after
    open_dispute(funded, opening(funded[4], "0.5"))
    assert balances(funded)["seller_held"] == 0
    assert (
        balances(funded)["seller_disputed"]
        == after["seller_held"] + after["seller_disputed"]
    )


@pytest.mark.parametrize("quantity", ["0", "-1", "NaN", "Infinity", "0.0000001"])
def test_invalid_quantities_reject_without_work(quantity):
    with pytest.raises(ValidationError):
        opening(uuid4(), quantity)


def test_dispute_scope_belongs_to_buyer_and_paid_order(funded):
    with pytest.raises(HTTPException) as denied:
        open_dispute(funded, buyer_id=funded[0][1])
    assert denied.value.status_code == 404
    with pytest.raises(HTTPException):
        open_dispute(funded, opening(uuid4()))
    with pytest.raises(HTTPException):
        open_dispute(funded, opening(funded[4], "2"))
    with pytest.raises(ValidationError):
        disputes.OpenCase.model_validate(
            {**opening(funded[4]).model_dump(), "refund_approved": True}
        )


def test_cancellation_and_dispute_quantities_are_disjoint(funded):
    ctx, order, _, observation, item_id = funded
    with ctx[0].begin() as db:
        cancellations.request(
            db,
            ctx[2],
            UUID(order["id"]),
            cancellations.Request(
                client_id=uuid4(),
                mode="cancel_now",
                reason="Partial cancellation",
                items=[{"item_id": item_id, "quantity": "0.5"}],
            ),
            now=observation.funded_at + timedelta(seconds=1),
        )
    with pytest.raises(HTTPException):
        open_dispute(
            funded,
            opening(item_id, "0.75"),
            now=observation.funded_at + timedelta(seconds=2),
        )
    assert (
        open_dispute(funded, now=observation.funded_at + timedelta(seconds=2))["items"][
            0
        ]["quantity"]
        == "0.5"
    )


def test_full_dispute_reclassifies_held_and_available_once_with_distinct_legs(funded):
    net = balances(funded)["seller_held"]
    move(funded, net // 2, "seller_held", "seller_available", "receipt_confirmed")
    opened = open_dispute(funded, opening(funded[4], "1"))
    assert not opened["financial_review_required"]
    after = balances(funded)
    assert after == {
        "seller_held": 0,
        "seller_available": 0,
        "seller_processing": 0,
        "seller_disputed": net,
    }


def test_processing_shortfall_is_recorded_without_fabricated_seizure(funded):
    net = balances(funded)["seller_held"]
    move(funded, net, "seller_held", "seller_available", "receipt_confirmed")
    move(funded, net, "seller_available", "seller_processing", "payout_requested")
    opened = open_dispute(funded, opening(funded[4], "1"))
    assert opened["financial_review_required"]
    assert balances(funded) == {
        "seller_held": 0,
        "seller_available": 0,
        "seller_processing": net,
        "seller_disputed": 0,
    }
    with funded[0][0]() as db:
        assert disputes.held_quantity(db, funded[4]) == 1


@pytest.mark.parametrize("speaker", ["buyer", "seller"])
def test_private_discussion_and_immediate_escalation_do_not_move_money(funded, speaker):
    ctx, order, _, observation, _ = funded
    opened = open_dispute(funded)
    before = balances(funded)
    case_id = UUID(opened["id"])
    statement = disputes.Statement(
        client_id=uuid4(), text="PRIVATE_DISPUTE_REPLY: please inspect the packaging"
    )
    now = observation.funded_at + timedelta(hours=1)
    with ctx[0].begin() as db:
        user = db.get(User, ctx[2] if speaker == "buyer" else ctx[1])
        first = disputes.statement(
            db, user, UUID(order["id"]), case_id, statement, now=now
        )
        assert (
            disputes.statement(db, user, UUID(order["id"]), case_id, statement, now=now)
            == first
        )
        entries = list(
            db.scalars(select(DisputeEntry).where(DisputeEntry.case_id == case_id))
        )
        assert entries and all(statement.text not in row.ciphertext for row in entries)
        result = disputes.escalate(
            db,
            user,
            UUID(order["id"]),
            case_id,
            disputes.Command(client_id=uuid4()),
            now=now,
        )
        assert result["state"] == "awaiting_support"
        assert result["escalation_due_at"] == opened["escalation_due_at"]
    assert balances(funded) == before


def test_nonparticipants_cannot_read_write_or_escalate_case(funded):
    ctx, order, _, observation, _ = funded
    opened = open_dispute(funded)
    stranger = SimpleNamespace(id=uuid4())
    for action in ["statement", "escalate"]:
        with pytest.raises(HTTPException) as denied, ctx[0].begin() as db:
            body = (
                disputes.Statement(client_id=uuid4(), text="Foreign access must fail")
                if action == "statement"
                else disputes.Command(client_id=uuid4())
            )
            getattr(disputes, action)(
                db,
                stranger,
                UUID(order["id"]),
                UUID(opened["id"]),
                body,
                now=observation.funded_at + timedelta(hours=1),
            )
        assert denied.value.status_code == 404


def test_original_48h_deadline_escalates_once_without_deciding_finances(funded):
    ctx, order, _, _, _ = funded
    opened = open_dispute(funded)
    before = balances(funded)
    due = opened["escalation_due_at"]
    event = SimpleNamespace(
        id=uuid4(), refs={"order_id": order["id"], "case_id": opened["id"]}
    )
    with pytest.raises(ValueError), ctx[0].begin() as db:
        disputes.expire(db, event, now=due - timedelta(microseconds=1))
    with ctx[0].begin() as db:
        disputes.expire(db, event, now=due)
        count = db.scalar(
            select(func.count())
            .select_from(DisputeEntry)
            .where(DisputeEntry.case_id == UUID(opened["id"]))
        )
        disputes.expire(db, event, now=due + timedelta(hours=1))
        assert (
            db.scalar(
                select(func.count())
                .select_from(DisputeEntry)
                .where(DisputeEntry.case_id == UUID(opened["id"]))
            )
            == count
        )
        result = disputes.summary(
            db, db.get(orders.CheckoutOrder, UUID(order["id"])), now=due
        )
        assert result["cases"][0]["state"] == "awaiting_support"
    assert balances(funded) == before


def test_concurrent_cases_cannot_overlap_same_paid_quantity(funded):
    def attempt(_):
        try:
            return open_dispute(funded, opening(funded[4], "1"))["id"]
        except HTTPException:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, range(2)))
    assert sum(value is not None for value in outcomes) == 1


def test_counted_merchandise_rejects_fractional_physical_base_quantity(request):
    from api.modules.catalog.models import CatalogProduct, CatalogUnit
    from api.modules.conversations.models import NegotiationSession

    ctx = request.getfixturevalue("chat")
    with ctx[0].begin() as db:
        neg = db.get(NegotiationSession, ctx[5])
        product = db.get(CatalogProduct, neg.product_id)
        product.quantity_kind = "count"
        product.base_unit = "piece"
        for unit in db.scalars(
            select(CatalogUnit).where(CatalogUnit.variant_id == neg.variant_id)
        ):
            if unit.id == neg.unit_id:
                unit.minimum_quantity = 1
                unit.increment = 1
            else:
                unit.active = False
    scope = request.getfixturevalue("funded_fixture")
    with pytest.raises(HTTPException):
        open_dispute(scope)
    assert open_dispute(scope, opening(scope[4], "1"))["items"][0]["quantity"] == "1"


def test_discussion_retry_changed_body_is_rejected_and_original_clock_remains(funded):
    ctx, order, _, observation, _ = funded
    opened = open_dispute(funded)
    body = disputes.Statement(
        client_id=uuid4(), text="The original private complaint reply"
    )
    with ctx[0].begin() as db:
        user = db.get(User, ctx[2])
        disputes.statement(
            db,
            user,
            UUID(order["id"]),
            UUID(opened["id"]),
            body,
            now=observation.funded_at + timedelta(hours=47),
        )
    with pytest.raises(HTTPException) as changed, ctx[0].begin() as db:
        disputes.statement(
            db,
            db.get(User, ctx[2]),
            UUID(order["id"]),
            UUID(opened["id"]),
            body.model_copy(update={"text": "Different reply with same command"}),
            now=observation.funded_at + timedelta(hours=47),
        )
    assert changed.value.status_code == 409
    with ctx[0]() as db:
        case = db.get(DisputeCase, UUID(opened["id"]))
        assert case.escalation_due_at == opened["escalation_due_at"]


@pytest.mark.parametrize("target", ["case", "item", "entry"])
@pytest.mark.parametrize("operation", ["update", "delete"])
def test_dispute_audit_scope_and_evidence_are_immutable(funded, target, operation):
    from sqlalchemy import delete, update
    from sqlalchemy.exc import DBAPIError

    opened = open_dispute(funded)
    case_id = UUID(opened["id"])
    model, condition, values = {
        "case": (DisputeCase, DisputeCase.id == case_id, {"reason": "missing"}),
        "item": (DisputeItem, DisputeItem.case_id == case_id, {"quantity": "0.25"}),
        "entry": (
            DisputeEntry,
            DisputeEntry.case_id == case_id,
            {"ciphertext": "forged evidence"},
        ),
    }[target]
    with pytest.raises(DBAPIError), funded[0][0].begin() as db:
        statement = (
            delete(model) if operation == "delete" else update(model).values(**values)
        )
        db.execute(statement.where(condition))
    with funded[0][0]() as db:
        assert db.scalar(select(func.count()).select_from(model).where(condition)) >= 1


def test_concurrent_identical_open_command_has_one_hold_and_case(funded):
    body = opening(funded[4], "1")
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(lambda _: open_dispute(funded, body)["id"], range(2)))
    assert len(set(result)) == 1
    with funded[0][0]() as db:
        assert disputes.held_quantity(db, funded[4]) == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(DisputeCase)
                .where(DisputeCase.order_id == UUID(funded[1]["id"]))
            )
            == 1
        )


def test_unpaid_order_cannot_open_financial_dispute(request):
    ctx, order = request.getfixturevalue("scenario")
    with pytest.raises(HTTPException), ctx[0].begin() as db:
        disputes.open_case(db, ctx[2], UUID(order["id"]), opening(uuid4()))

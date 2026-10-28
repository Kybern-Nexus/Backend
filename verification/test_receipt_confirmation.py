"""Buyer receipt facts are exact, private and never authority to release funds."""

# Shared fixture imports register the isolated commerce dependency chain.
# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError

from api.infrastructure.jobs.models import PersistedDeadline
from api.modules.commerce import checkout, orders, receipts, service
from api.modules.commerce.ledger import item_balances
from api.modules.commerce.ledger_models import LedgerEntry, LedgerItem, LedgerJournal
from api.modules.commerce.receipt_models import (
    ReceiptConfirmation,
    ReceiptItem,
    ReleaseReview,
)
from api.modules.commerce.shipment_models import LifecycleEvent
from verification.test_commerce_ledger import begin, evidence, observe
from verification.test_fulfilment import command as checkout_command
from verification.test_fulfilment_lifecycle import (
    buyer_cart,
    catalog,
    chat,
    funded,
    identity,
    perform,
    prepared,
    ready,
    scenario,
    work,
)
from verification.test_fulfilment_lifecycle_http import (
    command as http_command,
)
from verification.test_fulfilment_lifecycle_http import (
    issue_code,
    lifecycle_http,
    post,
)
from verification.test_marketplace_cart import body as cart_body

pytestmark = pytest.mark.integration


def selection(item_id, quantity="0.5", *, client_id=None):
    return receipts.Confirm(
        client_id=client_id or uuid4(),
        items=[receipts.Selection(item_id=item_id, quantity=quantity)],
    )


def balance_snapshot(factory, order_id, item_id):
    with factory() as db:
        journals = list(
            db.scalars(
                select(LedgerJournal.id).where(LedgerJournal.order_id == order_id)
            )
        )
        entries = list(
            db.scalars(
                select(LedgerEntry)
                .where(LedgerEntry.journal_id.in_(journals))
                .order_by(LedgerEntry.journal_id, LedgerEntry.ordinal)
            )
        )
        return (
            sorted(journals),
            [
                (row.ordinal, row.journal_id, row.account, row.amount_minor)
                for row in entries
            ],
            item_balances(db, item_id),
        )


@pytest.fixture
def received(request):
    funded_scope = request.getfixturevalue("funded")
    ready(funded_scope)
    perform(funded_scope, "notice")
    issued = perform(funded_scope, "code")
    perform(funded_scope, "handover", merchant=True, code=issued["code"])
    ctx, order, _, _, item_id = funded_scope
    ident = UUID(order["id"])
    with ctx[0]() as db:
        proof = receipts.handover(db, ident)
        proof_id, handed_at = proof.id, proof.occurred_at
    try:
        yield SimpleNamespace(
            funded=funded_scope,
            ctx=ctx,
            order=order,
            ident=ident,
            item_id=item_id,
            proof_id=proof_id,
            handed_at=handed_at,
        )
    finally:
        with ctx[0].begin() as db:
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.event_type == "commerce.release.review",
                    PersistedDeadline.refs["order_id"].astext == str(ident),
                )
            )


def confirm(scope, command, *, buyer_id=None, now=None):
    with scope.ctx[0].begin() as db:
        result = receipts.confirm(
            db,
            buyer_id or scope.ctx[2],
            scope.ident,
            command,
            now=now or scope.handed_at + timedelta(seconds=1),
        )
        return result.id


def test_partial_then_remaining_receipt_updates_exact_quantities_without_moving_funds(
    received,
):
    scope = received
    before = balance_snapshot(scope.ctx[0], scope.ident, scope.item_id)
    first = confirm(scope, selection(scope.item_id))
    with scope.ctx[0]() as db:
        summary = receipts.summary(db, db.get(orders.CheckoutOrder, scope.ident))
        assert summary["confirmation_available"]
        assert summary["items"][0]["confirmed_quantity"] == "0.5"
        assert summary["items"][0]["remaining_quantity"] == "0.5"
        assert summary["confirmation_due_at"] == scope.handed_at + timedelta(days=3)
    second = confirm(
        scope, selection(scope.item_id), now=scope.handed_at + timedelta(seconds=2)
    )
    assert second != first
    with scope.ctx[0]() as db:
        summary = receipts.summary(db, db.get(orders.CheckoutOrder, scope.ident))
        assert not summary["confirmation_available"] and not summary["release_enabled"]
        assert summary["items"][0]["confirmed_quantity"] == "1"
        assert summary["items"][0]["remaining_quantity"] == "0"
        assert set(summary["release_blockers"]) == set(receipts.BLOCKERS)
        reviews = list(
            db.scalars(
                select(ReleaseReview).where(ReleaseReview.order_id == scope.ident)
            )
        )
        assert len(reviews) == 2
        assert all(
            row.cause == "receipt" and set(row.blockers) == set(receipts.BLOCKERS)
            for row in reviews
        )
    assert balance_snapshot(scope.ctx[0], scope.ident, scope.item_id) == before


def test_same_client_replays_once_but_changed_payload_is_rejected(received):
    scope = received
    value = selection(scope.item_id)
    first = confirm(scope, value)
    assert confirm(scope, value, now=scope.handed_at + timedelta(minutes=1)) == first
    with pytest.raises(HTTPException) as changed:
        confirm(scope, selection(scope.item_id, "1", client_id=value.client_id))
    assert changed.value.status_code == 409
    with scope.ctx[0]() as db:
        assert receipts.confirmed(db, scope.item_id) == Decimal("0.5")
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReceiptConfirmation)
                .where(ReceiptConfirmation.order_id == scope.ident)
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReleaseReview)
                .where(ReleaseReview.order_id == scope.ident)
            )
            == 1
        )


@pytest.mark.parametrize(
    "quantity",
    ["0", "-1", "1000000000001", "0.0000001", "1e0", "NaN", 1, 0.5, True, None],
)
def test_receipt_input_requires_positive_bounded_exact_decimal_strings(quantity):
    with pytest.raises(ValidationError):
        receipts.Selection(item_id=uuid4(), quantity=quantity)


def test_duplicate_item_and_financial_injection_are_rejected():
    item = uuid4()
    value = {"item_id": item, "quantity": "0.5"}
    with pytest.raises(ValidationError):
        receipts.Confirm(client_id=uuid4(), items=[value, value])
    with pytest.raises(ValidationError):
        receipts.Confirm(client_id=uuid4(), items=[value], release_enabled=True)
    with pytest.raises(ValidationError):
        receipts.Confirm(client_id=uuid4(), items=[])
    with pytest.raises(ValidationError):
        receipts.Selection(**value, paid_amount_minor=1)


def test_quantity_exceeding_order_or_remaining_scope_is_rejected_atomically(received):
    scope = received
    before = balance_snapshot(scope.ctx[0], scope.ident, scope.item_id)
    with pytest.raises(HTTPException):
        confirm(scope, selection(scope.item_id, "2"))
    confirm(scope, selection(scope.item_id))
    with pytest.raises(HTTPException):
        confirm(scope, selection(scope.item_id, "0.75"))
    with scope.ctx[0]() as db:
        assert receipts.confirmed(db, scope.item_id) == Decimal("0.5")
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReceiptConfirmation)
                .where(ReceiptConfirmation.order_id == scope.ident)
            )
            == 1
        )
    assert balance_snapshot(scope.ctx[0], scope.ident, scope.item_id) == before


def test_concurrent_partial_confirmations_cannot_exceed_paid_quantity(received):
    scope = received
    before = balance_snapshot(scope.ctx[0], scope.ident, scope.item_id)

    def attempt(_):
        try:
            confirm(scope, selection(scope.item_id, "0.75"))
            return "confirmed"
        except HTTPException as error:
            assert error.status_code == 409
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == ["confirmed", "rejected"]
    with scope.ctx[0]() as db:
        assert receipts.confirmed(db, scope.item_id) == Decimal("0.75")
    assert balance_snapshot(scope.ctx[0], scope.ident, scope.item_id) == before


def test_foreign_buyer_and_actual_paid_item_from_another_order_are_denied(received):
    scope = received
    with pytest.raises(HTTPException) as denied:
        confirm(scope, selection(scope.item_id), buyer_id=scope.ctx[1])
    assert denied.value.status_code == 404
    # This second item is genuinely paid and belongs to the same buyer, but not this handover.
    ctx = scope.ctx
    with ctx[0].begin() as db:
        cart = service.view(db, ctx[2])
        saved = service.put_item(
            db, ctx[2], cart_body(ctx, expected_revision=cart["revision"])
        )
        review = checkout.prepare(db, ctx[2], checkout_command(ctx, saved))
        other = orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
    attempt_id = begin(ctx, other)
    observe(ctx, evidence(ctx, attempt_id))
    with ctx[0]() as db:
        other_item = db.scalar(
            select(LedgerItem.id).where(LedgerItem.order_id == UUID(other["id"]))
        )
    assert other_item and other_item != scope.item_id
    with pytest.raises(HTTPException) as foreign:
        confirm(scope, selection(other_item))
    assert foreign.value.status_code == 404
    with ctx[0]() as db:
        assert receipts.confirmed(db, scope.item_id) == 0
        assert receipts.confirmed(db, other_item) == 0


def test_receipt_without_verified_handover_cannot_create_receipt_or_review(request):
    funded_scope = request.getfixturevalue("funded")
    ctx, order, _, _, item = funded_scope
    ident = UUID(order["id"])
    before = balance_snapshot(ctx[0], ident, item)
    with pytest.raises(HTTPException):
        with ctx[0].begin() as db:
            receipts.confirm(db, ctx[2], ident, selection(item))
    with ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReceiptConfirmation)
                .where(ReceiptConfirmation.order_id == ident)
            )
            == 0
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReleaseReview)
                .where(ReleaseReview.order_id == ident)
            )
            == 0
        )
    assert balance_snapshot(ctx[0], ident, item) == before


def test_payment_recovery_blocks_new_receipt_facts(received):
    scope = received
    ctx, _, _, observation, _ = scope.funded
    observe(
        ctx,
        observation.model_copy(
            update={
                "event_id": str(uuid4()),
                "charge_id": "receipt-extra-" + str(uuid4()),
            }
        ),
    )
    before = balance_snapshot(ctx[0], scope.ident, scope.item_id)
    with pytest.raises(HTTPException):
        confirm(scope, selection(scope.item_id))
    with ctx[0]() as db:
        summary = receipts.summary(db, db.get(orders.CheckoutOrder, scope.ident))
        assert not summary["confirmation_available"] and not summary["release_enabled"]
        assert receipts.confirmed(db, scope.item_id) == 0
    assert balance_snapshot(ctx[0], scope.ident, scope.item_id) == before


def test_receipt_timestamp_cannot_precede_handover_or_previous_confirmation(received):
    scope = received
    with pytest.raises(HTTPException):
        confirm(
            scope,
            selection(scope.item_id),
            now=scope.handed_at - timedelta(microseconds=1),
        )
    confirm(scope, selection(scope.item_id), now=scope.handed_at + timedelta(minutes=2))
    with pytest.raises(HTTPException):
        confirm(
            scope, selection(scope.item_id), now=scope.handed_at + timedelta(minutes=1)
        )
    with scope.ctx[0]() as db:
        assert receipts.confirmed(db, scope.item_id) == Decimal("0.5")


@pytest.mark.parametrize(
    "model,field,value",
    [
        (ReceiptConfirmation, "fingerprint", "changed"),
        (ReceiptItem, "quantity", Decimal("0.25")),
        (ReleaseReview, "blockers", []),
    ],
)
@pytest.mark.parametrize("operation", ["update", "delete"])
def test_receipt_and_review_evidence_are_immutable(
    received, model, field, value, operation
):
    scope = received
    ident = confirm(scope, selection(scope.item_id))
    condition = (
        model.receipt_id == ident
        if model is ReceiptItem
        else model.order_id == scope.ident
    )
    with pytest.raises(DBAPIError):
        with scope.ctx[0].begin() as db:
            statement = (
                update(model).where(condition).values({field: value})
                if operation == "update"
                else delete(model).where(condition)
            )
            db.execute(statement)
    with scope.ctx[0]() as db:
        assert receipts.confirmed(db, scope.item_id) == Decimal("0.5")


def test_verified_handover_schedules_one_original_three_day_deadline(received):
    scope = received
    with scope.ctx[0].begin() as db:
        proof = receipts.handover(db, scope.ident)
        first = receipts.schedule_handover(db, proof)
        second = receipts.schedule_handover(db, proof)
        assert first.id == second.id
        assert first.due_at == scope.handed_at + timedelta(days=3)
        assert first.refs == {
            "order_id": str(scope.ident),
            "handover_id": str(scope.proof_id),
        }
        assert (
            db.scalar(
                select(func.count())
                .select_from(PersistedDeadline)
                .where(
                    PersistedDeadline.event_type == "commerce.release.review",
                    PersistedDeadline.refs["order_id"].astext == str(scope.ident),
                )
            )
            == 1
        )


def test_deadline_is_early_rejected_and_due_replay_records_one_blocked_review(received):
    scope = received
    due = scope.handed_at + timedelta(days=3)
    before = balance_snapshot(scope.ctx[0], scope.ident, scope.item_id)
    with pytest.raises(ValueError, match="not due"):
        with scope.ctx[0].begin() as db:
            deadline = receipts.schedule_handover(
                db, receipts.handover(db, scope.ident)
            )
            receipts.review_deadline(db, deadline, now=due - timedelta(microseconds=1))
    for _ in range(2):
        with scope.ctx[0].begin() as db:
            deadline = receipts.schedule_handover(
                db, receipts.handover(db, scope.ident)
            )
            receipts.review_deadline(db, deadline, now=due)
    with scope.ctx[0]() as db:
        reviews = list(
            db.scalars(
                select(ReleaseReview).where(ReleaseReview.order_id == scope.ident)
            )
        )
        assert len(reviews) == 1 and reviews[0].cause == "deadline"
        assert reviews[0].source_id == scope.proof_id
        assert reviews[0].reviewed_at == due
        assert set(reviews[0].blockers) == set(receipts.BLOCKERS)
        summary = receipts.summary(db, db.get(orders.CheckoutOrder, scope.ident))
        assert not summary["release_enabled"]
    assert balance_snapshot(scope.ctx[0], scope.ident, scope.item_id) == before


def test_cookie_csrf_owner_and_strict_receipt_http_contract(request):
    api = request.getfixturevalue("lifecycle_http")
    secret, _, _ = issue_code(api)
    assert (
        post(api, "merchant", "handover", http_command(3, code=secret)).status_code
        == 200
    )
    target = f"/api/v1/commerce/orders/{api.ident}/receipt"
    value = selection(api.funded[4]).model_dump(mode="json")
    assert api.anonymous.post(target, json=value).status_code == 401
    buyer = api.clients["buyer"]
    token = buyer.headers.pop("X-CSRF-Token")
    try:
        assert buyer.post(target, json=value).status_code == 403
    finally:
        buyer.headers["X-CSRF-Token"] = token
    assert api.clients["foreign"].post(target, json=value).status_code == 404
    assert api.clients["merchant"].post(target, json=value).status_code == 404
    assert buyer.post(target, json=value | {"funds_released": True}).status_code == 422
    before = balance_snapshot(api.ctx[0], api.ident, api.funded[4])
    response = buyer.post(target, json=value)
    assert (
        response.status_code == 200 and "no-store" in response.headers["cache-control"]
    )
    summary = response.json()["receipt_confirmation"]
    assert summary["items"][0]["confirmed_quantity"] == "0.5"
    assert (
        not summary["release_enabled"]
        and summary["release_blockers"] == receipts.BLOCKERS
    )
    assert secret not in response.text
    assert buyer.post(target, json=value).json() == response.json()
    assert (
        buyer.post(
            target,
            json=selection(
                api.funded[4], "1", client_id=UUID(value["client_id"])
            ).model_dump(mode="json"),
        ).status_code
        == 409
    )
    assert balance_snapshot(api.ctx[0], api.ident, api.funded[4]) == before


def test_counted_goods_cannot_confirm_fractional_physical_items(received):
    from api.modules.catalog.models import CatalogProduct

    scope = received
    with scope.ctx[0].begin() as db:
        item = db.get(LedgerItem, scope.item_id)
        db.get(
            CatalogProduct, UUID(item.terms["selection"]["product_id"])
        ).quantity_kind = "count"
    with pytest.raises(HTTPException):
        confirm(scope, selection(scope.item_id, "0.5"))
    confirm(scope, selection(scope.item_id, "1"))

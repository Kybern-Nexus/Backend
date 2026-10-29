"""Paid buyer cancellation intent pauses fulfilment, never executes a refund."""

# Shared fixtures register the real isolated commerce dependency chain.
# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select

from api.infrastructure.jobs.models import PersistedDeadline, utcnow
from api.modules.catalog.models import CatalogProduct, CatalogUnit, CatalogVariant
from api.modules.commerce import cancellations, ledger, orders, shipments
from api.modules.commerce.cancellation_models import (
    CancellationDecision,
    RequestCancellation,
)
from api.modules.commerce.ledger_models import LedgerEntry, LedgerItem
from api.modules.conversations.models import NegotiationSession
from api.v1.app.user.models.user_model import User
from verification.test_commerce_ledger import begin, evidence, observe
from verification.test_order_fulfilment import (
    act,
    buyer_cart,
    catalog,
    chat,
    dispatch,
    identity,
    packing,
    prepared,
    scenario,
    work,
)
from verification.test_order_fulfilment import (
    funded as funded_fixture,
)

pytestmark = pytest.mark.integration


@pytest.fixture(name="funded")
def paid_cancellation_scope(request):
    return request.getfixturevalue("funded_fixture")


@pytest.fixture
def delivery_scope(request):
    from api.modules.commerce import checkout, fulfilment, service
    from api.modules.commerce.fulfilment_schemas import Address, Update
    from verification.test_fulfilment import command as checkout_command

    ctx, _, _ = request.getfixturevalue("prepared")
    with ctx[0].begin() as db:
        fulfilment.update(
            db,
            db.get(User, ctx[1]),
            Update(
                expected_revision=1,
                delivery={
                    "enabled": True,
                    "coverage": "states",
                    "states": ["Lagos"],
                    "fee_minor": 0,
                    "dispatch_within_days": 1,
                    "estimated_min_days": 1,
                    "estimated_max_days": 2,
                },
            ),
        )
        cart = service.view(db, ctx[2])
        review = checkout.prepare(
            db,
            ctx[2],
            checkout_command(
                ctx,
                cart,
                method="delivery",
                revision=2,
                address=Address(
                    recipient="Synthetic Buyer",
                    phone="+2348000000000",
                    line="10 Synthetic Market Road",
                    city="Lagos",
                    state="Lagos",
                ),
            ),
        )
        order = orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
    aid = begin(ctx, order)
    observation = evidence(ctx, aid, funded_at=utcnow())
    observe(ctx, observation, now=utcnow())
    with ctx[0]() as db:
        item_id = db.scalar(select(LedgerItem.id).where(LedgerItem.attempt_id == aid))
    return ctx, order, aid, observation, item_id


def command(item_id, *, mode="cancel_now", quantity="1", client_id=None):
    return cancellations.Request(
        client_id=client_id or uuid4(),
        mode=mode,
        reason="Buyer changed requirements",
        items=[{"item_id": item_id, "quantity": quantity}],
    )


def submit(scope, body, *, now=None, buyer_id=None):
    ctx, order, *_ = scope
    with ctx[0].begin() as db:
        return cancellations.request(
            db, buyer_id or ctx[2], UUID(order["id"]), body, now=now
        )


def financial_snapshot(scope):
    ctx, _order, _, _, item_id = scope
    with ctx[0]() as db:
        item = db.get(LedgerItem, item_id)
        variant = db.get(CatalogVariant, UUID(item.terms["selection"]["variant_id"]))
        return (
            ledger.item_balances(db, item_id),
            db.scalar(
                select(func.count())
                .select_from(LedgerEntry)
                .where(LedgerEntry.item_id == item_id)
            ),
            variant.on_hand_base,
            variant.reserved_base,
        )


@pytest.mark.parametrize("mode", ["cancel_now", "wait_for_seller"])
def test_request_is_durable_private_exact_and_has_no_financial_effect(funded, mode):
    ctx, order, _, obs, item_id = funded
    before = financial_snapshot(funded)
    body = command(item_id, mode=mode)
    now = obs.funded_at + timedelta(seconds=1)
    first = submit(funded, body, now=now)
    assert first["state"] == (
        "refund_pending" if mode == "cancel_now" else "waiting_for_seller"
    )
    assert [(line["item_id"], line["quantity"]) for line in first["items"]] == [
        (str(item_id), "1")
    ]
    assert not first["refund_completed"] and not first["stock_restored"]
    assert first["wait_until"] == (
        now + timedelta(hours=24) if mode == "wait_for_seller" else None
    )
    assert submit(funded, body, now=now + timedelta(hours=25))["id"] == first["id"]
    with ctx[0]() as db:
        row = db.get(orders.CheckoutOrder, UUID(order["id"]))
        summary = cancellations.summary(db, row, now=now)
        assert summary["dispatch_paused"]
        assert summary["limitation"] == "affected_quantities_only"
        assert summary["refund_execution_pending"] == (mode == "cancel_now")
        deadlines = list(
            db.scalars(
                select(PersistedDeadline).where(
                    PersistedDeadline.event_type == "commerce.cancellation.expire",
                    PersistedDeadline.refs["request_id"].astext == first["id"],
                )
            )
        )
        assert len(deadlines) == (1 if mode == "wait_for_seller" else 0)
        if deadlines:
            assert deadlines[0].due_at == now + timedelta(hours=24)
    assert financial_snapshot(funded) == before


def test_changed_payload_overlap_and_foreign_owner_are_rejected(funded):
    ctx, _, _, obs, item_id = funded
    body = command(item_id, mode="wait_for_seller")
    submit(funded, body, now=obs.funded_at + timedelta(seconds=1))
    for changed in [
        body.model_copy(update={"reason": "Different reason"}),
        command(item_id),
    ]:
        with pytest.raises(HTTPException) as error:
            submit(funded, changed)
        assert error.value.status_code in {400, 409, 422}
    with pytest.raises(HTTPException) as foreign:
        submit(funded, body, buyer_id=ctx[1])
    assert foreign.value.status_code == 404
    with pytest.raises(HTTPException):
        submit(funded, command(uuid4()))


@pytest.mark.parametrize("quantity", ["0", "-1", "NaN", "Infinity", "1.0000001"])
def test_invalid_exact_quantities_fail_before_any_request(quantity):
    with pytest.raises(ValidationError):
        command(uuid4(), quantity=quantity)


def test_oversized_and_fractional_count_quantity_rejected(request):
    # Build counted merchandise before checkout/payment snapshots are frozen.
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
    funded = request.getfixturevalue("funded_fixture")
    for quantity in ["2", "0.5"]:
        with pytest.raises(HTTPException):
            submit(funded, command(funded[4], quantity=quantity))
    # Failed attempts did not consume the available cancellation quantity.
    assert submit(funded, command(funded[4]))["state"] == "refund_pending"


def test_wait_expiry_projects_even_if_worker_is_late_and_records_once(funded):
    ctx, order, _, obs, item_id = funded
    before = financial_snapshot(funded)
    now = obs.funded_at + timedelta(seconds=1)
    first = submit(funded, command(item_id, mode="wait_for_seller"), now=now)
    event = SimpleNamespace(
        id=uuid4(), refs={"order_id": order["id"], "request_id": first["id"]}
    )
    due = now + timedelta(hours=24)
    with pytest.raises(ValueError), ctx[0].begin() as db:
        cancellations.expire(db, event, now=due - timedelta(microseconds=1))
    with ctx[0].begin() as db:
        row = db.get(orders.CheckoutOrder, UUID(order["id"]))
        summary = cancellations.summary(db, row, now=due)
        assert summary["requests"][0]["state"] == "refund_pending"
        assert summary["refund_execution_pending"]
        cancellations.expire(db, event, now=due)
        cancellations.expire(db, event, now=due + timedelta(hours=1))
        assert (
            db.scalar(
                select(func.count())
                .select_from(CancellationDecision)
                .where(CancellationDecision.request_id == UUID(first["id"]))
            )
            == 1
        )
    assert financial_snapshot(funded) == before


def test_buyer_can_end_wait_early_without_seller_permission_and_retry(funded):
    ctx, order, _, obs, item_id = funded
    now = obs.funded_at + timedelta(seconds=1)
    first = submit(funded, command(item_id, mode="wait_for_seller"), now=now)
    end = cancellations.Command(client_id=uuid4())
    with pytest.raises(HTTPException) as foreign, ctx[0].begin() as db:
        cancellations.end_wait(
            db, ctx[1], UUID(order["id"]), UUID(first["id"]), end, now=now
        )
    assert foreign.value.status_code == 404
    with ctx[0].begin() as db:
        result = cancellations.end_wait(
            db,
            ctx[2],
            UUID(order["id"]),
            UUID(first["id"]),
            end,
            now=now + timedelta(minutes=1),
        )
        assert result["state"] == "refund_pending"
        assert (
            cancellations.end_wait(
                db,
                ctx[2],
                UUID(order["id"]),
                UUID(first["id"]),
                end,
                now=now + timedelta(days=2),
            )
            == result
        )


def test_wait_pauses_dispatch_and_dispatch_already_done_rejects_new_request(
    delivery_scope,
):
    funded = delivery_scope
    _ctx, _order, _, obs, item_id = funded
    act(funded, packing(), now=obs.funded_at + timedelta(seconds=1))
    body = command(item_id, mode="wait_for_seller")
    first = submit(funded, body, now=obs.funded_at + timedelta(seconds=2))
    with pytest.raises(HTTPException):
        act(funded, dispatch(), now=obs.funded_at + timedelta(seconds=3))
    # Idempotent existing intent remains readable despite the pending pause.
    assert submit(funded, body)["id"] == first["id"]


def test_new_request_after_dispatch_is_rejected(delivery_scope):
    funded = delivery_scope
    _, _, _, obs, item_id = funded
    act(funded, packing(), now=obs.funded_at + timedelta(seconds=1))
    act(funded, dispatch(), now=obs.funded_at + timedelta(seconds=2))
    with pytest.raises(HTTPException):
        submit(funded, command(item_id), now=obs.funded_at + timedelta(seconds=3))


def test_payment_recovery_blocks_cancellation_authority(funded):
    ctx, _, _, obs, item_id = funded
    observe(
        ctx,
        obs.model_copy(
            update={"event_id": str(uuid4()), "outcome": "refunded", "funded_at": None}
        ),
    )
    with pytest.raises(HTTPException):
        submit(funded, command(item_id))


def test_concurrent_distinct_requests_cannot_cancel_same_quantity_twice(funded):
    def attempt(_):
        try:
            return submit(funded, command(funded[4]))["id"]
        except HTTPException:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, range(2)))
    assert sum(value is not None for value in outcomes) == 1


def test_canonical_quantity_retry_and_strict_input(funded):
    body = command(funded[4], quantity="1.000000")
    result = submit(funded, body)
    assert (
        submit(funded, command(funded[4], quantity="1", client_id=body.client_id))["id"]
        == result["id"]
    )
    with pytest.raises(ValidationError):
        cancellations.Request.model_validate(
            {**body.model_dump(), "seller_approved": True}
        )
    with pytest.raises(ValidationError):
        cancellations.Request.model_validate(
            {**body.model_dump(), "items": body.items * 2}
        )


def test_unpaid_order_cannot_request_paid_cancellation(request):
    ctx, order = request.getfixturevalue("scenario")
    with pytest.raises(HTTPException), ctx[0].begin() as db:
        cancellations.request(db, ctx[2], UUID(order["id"]), command(uuid4()))


def test_cancellation_and_dispatch_race_have_one_authoritative_winner(delivery_scope):
    funded = delivery_scope
    _, _, _, obs, item_id = funded
    act(funded, packing(), now=obs.funded_at + timedelta(seconds=1))
    now = obs.funded_at + timedelta(seconds=2)

    def attempt(action):
        try:
            if action == "cancel":
                submit(funded, command(item_id), now=now)
            else:
                act(funded, dispatch(), now=now)
            return action
        except HTTPException:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, ["cancel", "dispatch"]))
    assert sum(value is not None for value in outcomes) == 1


@pytest.mark.parametrize("target", ["request", "item", "decision"])
@pytest.mark.parametrize("operation", ["update", "delete"])
def test_cancellation_audit_rows_cannot_be_rewritten_or_deleted(
    funded, target, operation
):
    from sqlalchemy import delete, update
    from sqlalchemy.exc import DBAPIError

    from api.modules.commerce.cancellation_models import CancellationItem

    ctx, order, _, obs, item_id = funded
    now = obs.funded_at + timedelta(seconds=1)
    saved = submit(funded, command(item_id, mode="wait_for_seller"), now=now)
    rid = UUID(saved["id"])
    with ctx[0].begin() as db:
        cancellations.end_wait(
            db,
            ctx[2],
            UUID(order["id"]),
            rid,
            cancellations.Command(client_id=uuid4()),
            now=now + timedelta(seconds=1),
        )
    model, condition, changes = {
        "request": (
            RequestCancellation,
            RequestCancellation.id == rid,
            {"reason": "Rewritten reason"},
        ),
        "item": (
            CancellationItem,
            CancellationItem.request_id == rid,
            {"quantity": "0.25"},
        ),
        "decision": (
            CancellationDecision,
            CancellationDecision.request_id == rid,
            {"occurred_at": now + timedelta(hours=1)},
        ),
    }[target]
    with pytest.raises(DBAPIError), ctx[0].begin() as db:
        statement = (
            delete(model) if operation == "delete" else update(model).values(**changes)
        )
        db.execute(statement.where(condition))
    with ctx[0]() as db:
        assert db.scalar(select(func.count()).select_from(model).where(condition)) == 1
        original = db.get(RequestCancellation, rid)
        assert original.reason == "Buyer changed requirements"
        assert original.wait_until == now + timedelta(hours=24)


def test_wait_clock_cannot_be_extended_or_duplicate_deadline_inserted(funded):
    from sqlalchemy import update
    from sqlalchemy.exc import DBAPIError

    from api.infrastructure.jobs.service import schedule

    ctx, order, _, obs, item_id = funded
    now = obs.funded_at + timedelta(seconds=1)
    saved = submit(funded, command(item_id, mode="wait_for_seller"), now=now)
    rid = UUID(saved["id"])
    with pytest.raises(DBAPIError), ctx[0].begin() as db:
        # Even moving both timestamps to satisfy the24h CHECK cannot rewrite audit.
        db.execute(
            update(RequestCancellation)
            .where(RequestCancellation.id == rid)
            .values(
                requested_at=now + timedelta(hours=1),
                wait_until=now + timedelta(hours=25),
            )
        )
    with pytest.raises(DBAPIError), ctx[0].begin() as db:
        schedule(
            db,
            "commerce.cancellation.expire",
            {"order_id": UUID(order["id"]), "request_id": rid},
            now + timedelta(hours=25),
        )
        db.flush()
    with ctx[0]() as db:
        assert db.get(RequestCancellation, rid).wait_until == now + timedelta(hours=24)


def test_direct_database_insert_cannot_exceed_paid_item_quantity(funded):
    from sqlalchemy.exc import DBAPIError

    from api.modules.commerce.cancellation_models import CancellationItem

    ctx, order, _, obs, item_id = funded
    saved = submit(funded, command(item_id), now=obs.funded_at + timedelta(seconds=1))
    with pytest.raises(DBAPIError), ctx[0].begin() as db:
        # A distinct, otherwise valid request may not double-cancel an existing line.
        row = RequestCancellation(
            order_id=UUID(order["id"]),
            buyer_id=ctx[2],
            client_id=uuid4(),
            fingerprint="0" * 64,
            mode="cancel_now",
            reason="Another cancellation",
            requested_at=obs.funded_at + timedelta(seconds=2),
        )
        db.add(row)
        db.flush()
        db.add(
            CancellationItem(request_id=row.id, item_id=item_id, quantity="0.000001")
        )
        db.flush()
    with ctx[0]() as db:
        assert cancellations.held_quantity(db, item_id) == 1
        assert db.get(RequestCancellation, UUID(saved["id"])) is not None


@pytest.mark.parametrize("violation", ["wrong_buyer", "before_payment", "invalid_wait"])
def test_direct_database_request_scope_and_original_wait_are_guarded(funded, violation):
    from sqlalchemy.exc import DBAPIError

    ctx, order, _, obs, _ = funded
    values = {
        "order_id": UUID(order["id"]),
        "buyer_id": ctx[2],
        "client_id": uuid4(),
        "fingerprint": "0" * 64,
        "mode": "wait_for_seller",
        "reason": "Scope guard verification",
        "requested_at": obs.funded_at + timedelta(seconds=1),
        "wait_until": obs.funded_at + timedelta(hours=24, seconds=1),
    }
    if violation == "wrong_buyer":
        values["buyer_id"] = ctx[1]
    elif violation == "before_payment":
        values["requested_at"] = obs.funded_at - timedelta(seconds=1)
        values["wait_until"] = obs.funded_at + timedelta(hours=24, seconds=-1)
    else:
        values["wait_until"] += timedelta(seconds=1)
    with pytest.raises(DBAPIError), ctx[0].begin() as db:
        db.add(RequestCancellation(**values))
        db.flush()


def test_requested_item_remains_blocked_for_proceeds_release(funded):
    from api.modules.commerce import item_release

    ctx, order, _, obs, item_id = funded
    before = financial_snapshot(funded)
    submit(
        funded,
        command(item_id, mode="wait_for_seller"),
        now=obs.funded_at + timedelta(seconds=1),
    )
    with ctx[0]() as db:
        row = db.get(orders.CheckoutOrder, UUID(order["id"]))
        item = db.get(LedgerItem, item_id)
        result = item_release.assess(
            db, row, item, now=obs.funded_at + timedelta(seconds=2)
        )
        assert "item_cancellation_pending" in result["blockers"]
        assert "dispute_workflow_unavailable" in result["blockers"]
    assert financial_snapshot(funded) == before

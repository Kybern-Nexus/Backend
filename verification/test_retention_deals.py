"""Explicit paid price reductions freeze targets without rewriting financial history."""

# Shared fixtures register the isolated commerce database chain.
# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.models import CatalogVariant
from api.modules.commerce import cancellations, ledger, orders, payments
from api.modules.commerce import revised_deals as retention
from api.modules.commerce.allocation import item_commission
from api.modules.commerce.ledger_models import LedgerEntry, LedgerItem
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.retention_models import RetentionAcceptance, RetentionProposal
from api.v1.app.user.models.user_model import User
from verification.test_commerce_ledger import begin, evidence, observe, quote
from verification.test_order_fulfilment import (
    buyer_cart,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
)

pytestmark = pytest.mark.integration


def test_accepted_deal_cancellation_never_reenters_quantity_refund_math(
    retention_scope, monkeypatch
):
    from api.modules.commerce import refund_plans

    ctx, order_id, request_id, _, started = retention_scope
    proposal, _ = proposed(retention_scope)
    accept(retention_scope, proposal["id"])

    def forbidden(*args, **kwargs):
        pytest.fail(
            "An accepted deal's replaced cancellation is not another quantity refund"
        )

    monkeypatch.setattr(refund_plans, "previous_quantities", forbidden)
    with ctx[0]() as db:
        from api.modules.commerce.order_models import CheckoutOrder

        result = refund_plans.scope(
            db,
            db.get(CheckoutOrder, order_id),
            "cancellation",
            request_id,
            now=started + timedelta(seconds=3),
        )
        assert (
            not result["eligible"]
            and result["items"] == []
            and result["amount_minor"] == 0
        )


def funded_order(request, *, taxes=0, fee=17):
    ctx, order = request.getfixturevalue("scenario")
    data = quote(order).model_dump()
    keys = list(data["provider_fees"])
    data["provider_fees"] = {key: fee for key in keys}
    data["buyer_taxes"] = {key: taxes for key in keys}
    data["seller_taxes"] = {key: taxes for key in keys}
    aid = begin(ctx, order, payments.TrustedCheckoutQuote.model_validate(data))
    obs = evidence(ctx, aid, funded_at=utcnow())
    observe(ctx, obs, now=utcnow())
    with ctx[0]() as db:
        item_id = db.scalar(select(LedgerItem.id).where(LedgerItem.attempt_id == aid))
    now = obs.funded_at + timedelta(seconds=1)
    with ctx[0].begin() as db:
        waiting = cancellations.request(
            db,
            ctx[2],
            UUID(order["id"]),
            cancellations.Request(
                client_id=uuid4(),
                mode="wait_for_seller",
                reason="Considering cancellation",
                items=[{"item_id": item_id, "quantity": "0.5"}],
            ),
            now=now,
        )
    return ctx, UUID(order["id"]), UUID(waiting["id"]), item_id, now


@pytest.fixture
def retention_scope(request):
    return funded_order(request)


def proposed(scope, *, amount=90000, client_id=None, now=None, seller_id=None):
    ctx, order_id, request_id, item_id, started = scope
    body = retention.Propose(
        client_id=client_id or uuid4(),
        items=[{"item_id": item_id, "new_total_minor": amount}],
    )
    with ctx[0].begin() as db:
        result = retention.proposal(
            db,
            db.get(User, seller_id or ctx[1]),
            order_id,
            request_id,
            body,
            now=now or started + timedelta(seconds=1),
        )
    return result, body


def accept(
    scope, proposal_id, *, client_id=None, now=None, buyer_id=None, acknowledged=True
):
    ctx, order_id, request_id, _, started = scope
    body = retention.Command(client_id=client_id or uuid4(), acknowledged=acknowledged)
    with ctx[0].begin() as db:
        return retention.accept(
            db,
            buyer_id or ctx[2],
            order_id,
            request_id,
            UUID(proposal_id),
            body,
            now=now or started + timedelta(seconds=2),
        )


def unchanged(scope):
    ctx, _, _, item_id, _ = scope
    with ctx[0]() as db:
        item = db.get(LedgerItem, item_id)
        variant = db.get(CatalogVariant, UUID(item.terms["selection"]["variant_id"]))
        return (
            item.paid_merchandise_minor,
            item.commission_minor,
            item.seller_net_minor,
            ledger.item_balances(db, item_id),
            db.scalar(
                select(func.count())
                .select_from(LedgerEntry)
                .where(LedgerEntry.item_id == item_id)
            ),
            variant.on_hand_base,
            variant.reserved_base,
        )


def test_price_only_acceptance_preserves_paid_history_full_quantity_and_original_clock(
    retention_scope,
):
    scope = retention_scope
    before = unchanged(scope)
    proposal, _ = proposed(scope)
    assert proposal["items"][0]["quantity"] == "1"
    assert proposal["items"][0]["new_paid_total_minor"] == 90000
    assert proposal["items"][0]["refund_due_minor"] == before[0] - 90000
    assert proposal["delivery_unchanged"] and proposal["full_original_quantities"]
    assert proposal["additional_refund_fees_minor"] is None
    assert not proposal["refund_execution_pending"]
    value = accept(scope, proposal["id"])
    assert value["state"] == "deal_accepted"
    assert value["refund_execution_pending"] and not value["refund_completed"]
    assert unchanged(scope) == before
    with scope[0][0]() as db:
        recorded = retention.accepted(db, scope[2])
        line = recorded.terms["items"][0]
        assert line["new_commission_minor"] == item_commission(
            line["new_commission_basis_minor"],
            waiver_eligible=line["commission_basis_points"] == 0,
        )
        assert (
            line["new_seller_net_minor"]
            == 90000 - line["new_commission_minor"] - line["known_provider_fee_minor"]
        )
        assert (
            recorded.terms["expires_at"] == (scope[4] + timedelta(hours=24)).isoformat()
        )
    for key in [
        "new_seller_net_minor",
        "known_provider_fee_minor",
        "new_commission_minor",
        "commission_basis_points",
        "promotion_minor",
    ]:
        assert key not in value["items"][0]


def test_proposal_and_acceptance_replay_do_not_depend_on_live_wait_window(
    retention_scope,
):
    scope = retention_scope
    created, body = proposed(scope)
    cid = uuid4()
    accepted = accept(scope, created["id"], client_id=cid)
    ctx, order_id, rid, _, now = scope
    with ctx[0].begin() as db:
        assert (
            retention.proposal(
                db,
                db.get(User, ctx[1]),
                order_id,
                rid,
                body,
                now=now + timedelta(days=3),
            )
            == created
        )
    assert (
        accept(scope, created["id"], client_id=cid, now=now + timedelta(days=3))
        == accepted
    )
    with pytest.raises(HTTPException):
        accept(scope, created["id"], acknowledged=False)


def test_latest_proposal_must_be_reviewed_and_original_expiry_never_moves(
    retention_scope,
):
    scope = retention_scope
    first, _ = proposed(scope)
    second, _ = proposed(scope, amount=85000, now=scope[4] + timedelta(hours=1))
    assert first["expires_at"] == second["expires_at"]
    with pytest.raises(HTTPException) as stale:
        accept(scope, first["id"], now=scope[4] + timedelta(hours=2))
    assert stale.value.status_code == 409
    assert (
        accept(scope, second["id"], now=scope[4] + timedelta(hours=2))["state"]
        == "deal_accepted"
    )


def test_owner_and_explicit_buyer_acknowledgment_boundaries(retention_scope):
    scope = retention_scope
    with pytest.raises(HTTPException) as seller:
        proposed(scope, seller_id=scope[0][2])
    assert seller.value.status_code == 404
    proposal, _ = proposed(scope)
    with pytest.raises(HTTPException) as buyer:
        accept(scope, proposal["id"], buyer_id=scope[0][1])
    assert buyer.value.status_code == 404
    with pytest.raises(HTTPException):
        accept(scope, proposal["id"], acknowledged=False)
    assert accept(scope, proposal["id"])["state"] == "deal_accepted"


@pytest.mark.parametrize("amount", [True, -1, 1.5, "90000", 9007199254740992])
def test_proposed_money_is_strict_bounded_integer(amount):
    with pytest.raises(ValidationError):
        retention.Propose(
            client_id=uuid4(), items=[{"item_id": uuid4(), "new_total_minor": amount}]
        )


def test_price_increases_no_reduction_and_fee_shortfall_reject(retention_scope):
    scope = retention_scope
    old = unchanged(scope)[0]
    for amount in [old, old + 1, 0]:
        with pytest.raises(HTTPException):
            proposed(scope, amount=amount)
    assert proposed(scope)[0]["state"] == "proposed"


def test_changed_command_payload_and_unselected_item_reject(retention_scope):
    scope = retention_scope
    _, body = proposed(scope)
    with pytest.raises(HTTPException) as changed:
        proposed(scope, amount=85000, client_id=body.client_id)
    assert changed.value.status_code == 409
    ctx, oid, rid, _, now = scope
    with pytest.raises(HTTPException), ctx[0].begin() as db:
        retention.proposal(
            db,
            db.get(User, ctx[1]),
            oid,
            rid,
            retention.Propose(
                client_id=uuid4(), items=[{"item_id": uuid4(), "new_total_minor": 100}]
            ),
            now=now + timedelta(seconds=2),
        )


def test_tax_changes_require_authoritative_quote(request):
    scope = funded_order(request, taxes=1)
    with pytest.raises(HTTPException) as tax:
        proposed(scope)
    assert tax.value.status_code == 503


def test_missing_locked_commission_rate_never_infers_waiver(request, monkeypatch):
    original = payments.allocations

    def without_rate(*args, **kwargs):
        result = original(*args, **kwargs)
        return [
            {
                key: value
                for key, value in line.items()
                if key != "commission_basis_points"
            }
            for line in result
        ]

    with monkeypatch.context() as patch:
        patch.setattr(payments, "allocations", without_rate)
        scope = funded_order(request)
    with pytest.raises(HTTPException) as missing:
        proposed(scope)
    assert missing.value.status_code == 503


def test_original_wait_expiry_and_buyer_cancel_win_over_new_acceptance(retention_scope):
    scope = retention_scope
    proposal, _ = proposed(scope)
    with pytest.raises(HTTPException):
        accept(scope, proposal["id"], now=scope[4] + timedelta(hours=24))
    ctx, oid, rid, _, now = scope
    with ctx[0].begin() as db:
        cancellations.end_wait(
            db,
            ctx[2],
            oid,
            rid,
            cancellations.Command(client_id=uuid4()),
            now=now + timedelta(minutes=1),
        )
    with pytest.raises(HTTPException):
        accept(scope, proposal["id"], now=now + timedelta(minutes=2))


def test_acceptance_and_immediate_cancel_have_one_winner(retention_scope):
    scope = retention_scope
    proposal, _ = proposed(scope)
    ctx, oid, rid, _, now = scope

    def race(action):
        try:
            if action == "accept":
                accept(scope, proposal["id"], now=now + timedelta(minutes=1))
            else:
                with ctx[0].begin() as db:
                    cancellations.end_wait(
                        db,
                        ctx[2],
                        oid,
                        rid,
                        cancellations.Command(client_id=uuid4()),
                        now=now + timedelta(minutes=1),
                    )
            return action
        except HTTPException:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(race, ["accept", "cancel"]))
    assert sum(value is not None for value in result) == 1


@pytest.mark.parametrize("rate", [0, 300])
def test_zero_rounded_commission_still_uses_explicit_locked_rate(
    request, monkeypatch, rate
):
    from api.modules.catalog.models import CatalogProduct
    from api.modules.conversations.models import NegotiationSession

    ctx = request.getfixturevalue("chat")
    with ctx[0].begin() as db:
        product = db.get(CatalogProduct, db.get(NegotiationSession, ctx[5]).product_id)
        product.asking_price_minor = 16
        product.private_minimum_minor = 1
    # Synthetic authoritative eligibility feeds the genuine payment allocation;
    # no historical ledger/commission evidence is rewritten after settlement.
    monkeypatch.setattr(
        payments.benefits,
        "merchant_status",
        lambda *args, **kwargs: {
            "status": "waiver_active" if rate == 0 else "not_eligible",
            "waiver_active": rate == 0,
        },
    )
    scope = funded_order(request, fee=0)
    result, _ = proposed(scope, amount=15)
    with ctx[0]() as db:
        row = retention.latest(db, scope[2])
        line = row.terms["items"][0]
        assert line["original_commission_minor"] == 0
        assert line["commission_basis_points"] == rate
        assert line["new_commission_minor"] == 0
    assert result["items"][0]["refund_due_minor"] == 1


def test_acceptance_cannot_precede_proposal(retention_scope):
    scope = retention_scope
    proposal, _ = proposed(scope, now=scope[4] + timedelta(hours=1))
    with pytest.raises(HTTPException) as earlier:
        accept(scope, proposal["id"], now=scope[4] + timedelta(minutes=1))
    assert earlier.value.status_code == 409


def test_other_cancellation_scope_blocks_repricing_original_full_line(retention_scope):
    scope = retention_scope
    ctx, oid, _, item_id, now = scope
    with ctx[0].begin() as db:
        cancellations.request(
            db,
            ctx[2],
            oid,
            cancellations.Request(
                client_id=uuid4(),
                mode="cancel_now",
                reason="Another affected quantity",
                items=[{"item_id": item_id, "quantity": "0.25"}],
            ),
            now=now + timedelta(seconds=1),
        )
    with pytest.raises(HTTPException):
        proposed(scope, now=now + timedelta(seconds=2))

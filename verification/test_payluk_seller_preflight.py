"""Real original-capture/receipt/refund sources; no provider I/O or money writes."""

# ruff: noqa: F401, F811
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import sessionmaker

from api.infrastructure.jobs.models import PersistedDeadline
from api.infrastructure.payluk_application import apply_capture
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_seller_settlement import inspect_order
from api.modules.commerce import receipts, release_orchestration
from api.modules.commerce.coverage import LocalCoverage
from api.modules.commerce.ledger_models import LedgerItem, LedgerJournal
from api.modules.commerce.orchestration_models import ReleaseIntent
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.v1.app.user.models.user_model import User
from verification.test_buyer_wallet_workflow import approved_wallet_refund
from verification.test_fulfilment_lifecycle import perform
from verification.test_order_fulfilment import act, packing
from verification.test_payluk_application import verified
from verification.test_payluk_capture_workflow import (
    buyer_cart,
    capture,
    case,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def seller_order(capture):
    cfg, at = verified(capture)
    ctx = capture[0]
    with ctx[0].begin() as db:
        apply_capture(db, ctx[2], capture[1], config=cfg, now=at)
        order = db.get(CheckoutOrder, db.get(PaymentAttempt, capture[1]).order_id)
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id == order.id))
        values = ctx, cfg, order.id, order.reference, item.id, at
    try:
        yield values
    finally:
        with ctx[0].begin() as db:
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.refs["order_id"].astext == str(values[2]),
                    PersistedDeadline.event_type == "commerce.release.review",
                )
            )


def inspect(scope, *, at=None):
    ctx, cfg, _, ref, _, now = scope
    factory = sessionmaker(bind=ctx[0].kw["bind"], expire_on_commit=True)
    return inspect_order(
        factory, ref, config=cfg, now=at or now + timedelta(seconds=10)
    )


def test_preflight_uses_locked_commission_and_does_not_create_money_or_intents(
    seller_order,
):
    ctx, cfg, ident, _, item_id, _ = seller_order
    with ctx[0]() as db:
        item = db.get(LedgerItem, item_id)
        expected = (
            item.commission_basis_minor,
            item.commission_minor,
            item.seller_net_minor,
        )
        before = (
            db.scalar(select(func.count()).select_from(LedgerJournal)),
            db.scalar(select(func.count()).select_from(ReleaseIntent)),
        )
    result = inspect(seller_order)
    assert (
        result.commission_basis_minor,
        result.commission_minor,
        result.seller_net_minor,
    ) == expected
    assert "handover_unverified" in result.local_blockers
    assert "exact_commission_routing_and_collection" in result.contract_blockers
    assert result.report()["release_submission_enabled"] is False
    with ctx[0]() as db:
        after = (
            db.scalar(select(func.count()).select_from(LedgerJournal)),
            db.scalar(select(func.count()).select_from(ReleaseIntent)),
        )
    assert before == after


def test_unknown_reference_and_changed_seller_profile_fail_closed(seller_order):
    ctx, cfg, _, _, _, _ = seller_order
    with pytest.raises(CaptureNeedsReview):
        inspect_order(ctx[0], "MP-UNKNOWN", config=cfg)
    with ctx[0].begin() as db:
        db.get(User, ctx[1]).phone = None
    assert "seller_identity_requires_review" in inspect(seller_order).local_blockers


def test_approved_refund_remains_a_release_blocker(approved_wallet_refund):
    ctx, cfg, ident, _ = approved_wallet_refund
    from api.modules.buyer_wallet.models import WalletRefund

    with ctx[0]() as db:
        refund = db.get(WalletRefund, ident)
        reference = db.get(CheckoutOrder, refund.order_id).reference
    result = inspect_order(ctx[0], reference, config=cfg)
    assert "buyer_refund_obligation" in result.local_blockers
    assert not result.report()["local_eligibility_satisfied"]


def test_verified_full_receipt_does_not_imply_commission_collection(seller_order):
    ctx, cfg, ident, ref, item_id, at = seller_order
    funded = (ctx, {"id": str(ident)}, None, None, item_id)
    act(funded, packing(), now=at + timedelta(seconds=1))
    perform(funded, "ready", merchant=True, now=at + timedelta(seconds=2))
    perform(funded, "notice", now=at + timedelta(seconds=3))
    issued = perform(funded, "code", now=at + timedelta(seconds=4))
    perform(
        funded,
        "handover",
        merchant=True,
        code=issued["code"],
        now=at + timedelta(seconds=5),
    )
    with ctx[0].begin() as db:
        item = db.get(LedgerItem, item_id)
        receipts.confirm(
            db,
            ctx[2],
            ident,
            receipts.Confirm(
                client_id=uuid4(),
                items=[
                    receipts.Selection(item_id=item_id, quantity=str(item.quantity))
                ],
            ),
            now=at + timedelta(seconds=6),
        )
        release_orchestration.prepare(
            db, item_id, LocalCoverage(), now=at + timedelta(seconds=7)
        )
    result = inspect(seller_order, at=at + timedelta(seconds=8))
    assert not result.local_blockers, result.local_blockers
    assert result.intent_id and result.commission_minor > 0
    assert (
        not result.report()["commission_collected"]
        and not result.report()["release_submission_enabled"]
    )
    from api.modules.commerce import disputes

    with ctx[0].begin() as db:
        item = db.get(LedgerItem, item_id)
        disputes.open_case(
            db,
            ctx[2],
            ident,
            disputes.OpenCase(
                client_id=uuid4(),
                reason="damaged",
                detail="Synthetic damaged item after receipt",
                items=[
                    receipts.Selection(item_id=item_id, quantity=str(item.quantity))
                ],
            ),
            now=at + timedelta(seconds=9),
        )
    changed = inspect(seller_order, at=at + timedelta(seconds=10))
    assert "item_dispute_pending" in changed.local_blockers
    assert "release_intent_coverage_changed" in changed.local_blockers


def test_canonical_settlement_review_blocks_local_release_preflight(seller_order):
    from api.infrastructure.payluk_order_models import PaylukOrderBinding
    from api.infrastructure.payluk_settlement_poll_models import PaylukSettlementPoll

    ctx, cfg, _, _, item_id, at = seller_order
    with ctx[0].begin() as db:
        attempt = db.get(LedgerItem, item_id).attempt_id
        binding = db.get(PaylukOrderBinding, attempt)
        db.add(
            PaylukSettlementPoll(
                attempt_id=attempt,
                credential_scope=binding.credential_scope,
                context_digest=binding.context_digest,
                state="review",
                attempts=0,
                next_at=at,
                created_at=at,
            )
        )
    try:
        assert (
            "provider_settlement_requires_review"
            in inspect(seller_order).local_blockers
        )
    finally:
        with ctx[0].begin() as db:
            db.execute(
                delete(PaylukSettlementPoll).where(
                    PaylukSettlementPoll.attempt_id == attempt
                )
            )


@pytest.mark.parametrize(
    "record_style",
    ["legacy", "wrong_reference", "wrong_escrow", "different_cash_credit"],
)
def test_legacy_release_reconciliation_links_exact_old_binding_without_new_credit(
    seller_order, record_style
):
    from api.infrastructure.payluk_order_models import PaylukOrderBinding
    from api.modules.commerce import item_release, ledger, release_reconciliation
    from api.modules.commerce.execution_models import ItemRelease
    from api.modules.commerce.orchestration_models import (
        FinanceCase,
        ReleaseReconciliation,
        ReleaseResponse,
    )

    ctx, cfg, order_id, _, item_id, at = seller_order
    funded = (ctx, {"id": str(order_id)}, None, None, item_id)
    act(funded, packing(), now=at + timedelta(seconds=1))
    perform(funded, "ready", merchant=True, now=at + timedelta(seconds=2))
    perform(funded, "notice", now=at + timedelta(seconds=3))
    issued = perform(funded, "code", now=at + timedelta(seconds=4))
    perform(
        funded,
        "handover",
        merchant=True,
        code=issued["code"],
        now=at + timedelta(seconds=5),
    )
    with ctx[0].begin() as db:
        item = db.get(LedgerItem, item_id)
        receipts.confirm(
            db,
            ctx[2],
            order_id,
            receipts.Confirm(
                client_id=uuid4(),
                items=[
                    receipts.Selection(item_id=item_id, quantity=str(item.quantity))
                ],
            ),
            now=at + timedelta(seconds=6),
        )
        intent = release_orchestration.prepare(
            db, item_id, LocalCoverage(), now=at + timedelta(seconds=7)
        )
        binding = db.get(PaylukOrderBinding, item.attempt_id)
        intent.submitted_at = at + timedelta(seconds=8)
        legacy_operation = "payluk:release:" + intent.reference
        event = "payluk:release:" + binding.escrow_id
        if record_style == "wrong_reference":
            legacy_operation += "-unrelated"
        if record_style == "wrong_escrow":
            event = "payluk:release:" + "9" * 24
        if record_style == "different_cash_credit":
            legacy_operation = "payluk:credit:" + "8" * 24
            event = "payluk:release:" + "8" * 24
        approval = item_release.TrustedRelease(
            provider="payluk",
            event_id=event,
            operation_id=legacy_operation,
            item_id=item.id,
            coverage_version=intent.coverage_version,
            cumulative_quantity=str(intent.cumulative_quantity),
            amount_minor=intent.amount_minor,
            observed_at=at + timedelta(seconds=9),
        )
        result = release_orchestration.Result(
            provider="payluk",
            reference=intent.reference,
            event_id=event,
            outcome="approved",
            observed_at=approval.observed_at,
            approval=approval,
        )
        booked = release_orchestration.observe(
            db, intent.id, result, LocalCoverage(), now=at + timedelta(seconds=9)
        )
        assert booked.state == "approved"
        intent.state = "needs_review"
        intent.reason = "release_booking_blocked"
        case = release_orchestration.open_case(
            db,
            "release",
            intent.id,
            "provider_event_conflict",
            financial_hold=True,
            now=at + timedelta(seconds=10),
        )
        case.state = "resolved"  # Reproduce the reported historical state.
        case_id, intent_id, revision = case.id, intent.id, case.revision
        before = ledger.item_balances(db, item.id)
        native = db.scalar(select(ItemRelease).where(ItemRelease.item_id == item.id))
        native_id = native.id
        cash_operation = "payluk:credit:" + "7" * 24
        fresh_approval = approval.model_copy(
            update={
                "event_id": "payluk:release:" + "7" * 24,
                "operation_id": cash_operation,
                "observed_at": at + timedelta(seconds=11),
            }
        )
        fresh = result.model_copy(
            update={
                "event_id": fresh_approval.event_id,
                "observed_at": fresh_approval.observed_at,
                "approval": fresh_approval,
            }
        )
    with ctx[0].begin() as db:
        outcome = release_reconciliation.finish(
            db,
            case_id,
            fresh,
            expected_revision=revision,
            source=LocalCoverage(),
            now=at + timedelta(seconds=12),
        )
        assert ledger.item_balances(db, item_id) == before
        assert (
            db.scalar(
                select(func.count())
                .select_from(ItemRelease)
                .where(ItemRelease.item_id == item_id)
            )
            == 1
        )
        assert db.get(ItemRelease, native_id).operation_id == legacy_operation
        assert db.get(ReleaseIntent, intent_id).operation_id == legacy_operation
        if record_style == "legacy":
            assert outcome == {
                "status": "resolved",
                "changed": True,
                "outcome": "already_booked",
                "legacy_operation_linked": True,
            }
            assert not db.get(FinanceCase, case_id).financial_hold
            assert db.get(ReleaseIntent, intent_id).state == "cancelled"
            proof = db.scalar(
                select(ReleaseReconciliation).where(
                    ReleaseReconciliation.case_id == case_id
                )
            )
            assert proof.release_id == native_id
            assert (
                db.get(ReleaseResponse, proof.response_id).facts["approval"][
                    "operation_id"
                ]
                == cash_operation
            )
        else:
            assert outcome["status"] == "review_required" and not outcome["changed"]
            assert db.get(FinanceCase, case_id).financial_hold
            assert db.get(ReleaseIntent, intent_id).state == "needs_review"
            from sqlalchemy.exc import DBAPIError

            response = db.scalar(
                select(ReleaseResponse).where(
                    ReleaseResponse.intent_id == intent_id,
                    ReleaseResponse.facts["approval"]["operation_id"].astext
                    == cash_operation,
                )
            )
            with (
                pytest.raises(DBAPIError, match="matching booked provider evidence"),
                db.begin_nested(),
            ):
                db.add(
                    ReleaseReconciliation(
                        id=uuid4(),
                        case_id=case_id,
                        case_revision=revision,
                        response_id=response.id,
                        release_id=native_id,
                        outcome="already_booked",
                        recorded_at=at + timedelta(seconds=12),
                    )
                )
                db.flush()

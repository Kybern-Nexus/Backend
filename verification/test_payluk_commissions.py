"""Actual paid-sale scopes and synthetic canonical merchant receipts; no live I/O."""

# ruff: noqa: F401, F811
import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError

from api.infrastructure import payluk_commissions as commissions
from api.infrastructure.payluk_api import (
    CanonicalRecord,
    PaylukAPIUnavailable,
    major_units,
    minor_units,
)
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_commission_models import (
    PaylukCommissionObservation as Observation,
)
from api.infrastructure.payluk_crypto import open_payload
from api.modules.commerce import payouts, refund_fees
from api.modules.commerce.ledger_models import LedgerItem, LedgerJournal
from api.modules.commerce.orchestration_models import FinanceCase
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.payout_models import PayoutRequest
from api.modules.commerce.refund_fee_models import CommissionCollection
from verification.test_checkout_orders import prepared as original_prepared
from verification.test_payluk_seller_preflight import (
    buyer_cart,
    capture,
    case,
    catalog,
    chat,
    identity,
    scenario,
    seller_order,
    work,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def commission_mode(request):
    return getattr(request, "param", "regular")


@pytest.fixture
def prepared(request, buyer_cart, commission_mode):
    if commission_mode == "waived":
        from api.infrastructure.jobs.models import utcnow
        from api.modules.commerce import benefits
        from api.modules.commerce.benefit_models import WaitlistEntry
        from api.v1.app.store.models.store_model import Store
        from api.v1.app.user.models.user_model import User

        ctx, _ = buyer_cart
        with ctx[0].begin() as db:
            seller = db.get(User, ctx[1])
            db.add(
                WaitlistEntry(
                    email_digest=benefits.email_digest(seller.email),
                    joined_at=utcnow() - timedelta(days=1),
                    source_ref="synthetic-waitlist-provenance",
                )
            )
            db.flush()
            benefits.record_first_activation(db, db.get(Store, ctx[3]))
            assert benefits.merchant_status(db, seller.id)["waiver_active"]
    source = original_prepared.__wrapped__(request)
    try:
        yield next(source)
    finally:
        try:
            next(source)
        except StopIteration:
            pass


@pytest.fixture
def scope(seller_order, commission_mode):
    ctx, cfg, order_id, ref, item_id, at = seller_order
    now = at + timedelta(minutes=2)
    with ctx[0].begin() as db:
        attempt, item, expected = commissions.load(db, ref, cfg)
        assert (
            item.commission_minor == 0
            if commission_mode == "waived"
            else item.commission_minor > 0
        )
        aid = attempt.id
        data = {
            "id": "d" * 24,
            "reference": "CMSN-synthetic",
            "transactionType": "commission",
            "creditType": "credit",
            "status": "success",
            "currency": "NGN",
            "amount": major_units(item.commission_minor),
            "fee": "0.00",
            "createdAt": now.isoformat(),
            "merchantId": cfg.PAYLUK_MERCHANT_ID,
            "escrowDetails": {
                "paymentToken": expected.token,
                "amount": major_units(expected.merchandise_minor),
            },
            "metadata": {"private": "synthetic-private-evidence"},
        }
    try:
        yield ctx[0], cfg, ref, item_id, aid, now, data
    finally:
        with ctx[0].begin() as db:
            from api.modules.commerce.rebate_models import CommissionRebate
            db.execute(delete(CommissionRebate).where(CommissionRebate.attempt_id == aid))
            db.execute(delete(Observation).where(Observation.attempt_id == aid))
            db.execute(
                delete(CommissionCollection).where(
                    CommissionCollection.item_id == item_id
                )
            )


def apply(scope, data=None):
    factory, cfg, ref, _, _, now, original = scope
    data = original if data is None else data
    with factory.begin() as db:
        return commissions.apply_record(
            db, ref, data["reference"], CanonicalRecord(data), cfg, now
        )


def test_exact_receipt_records_once_preserves_private_proof_and_does_not_release(scope):
    factory, cfg, _, item_id, _, _, data = scope
    with factory() as db:
        before = (
            db.scalar(select(func.count()).select_from(LedgerJournal)),
            db.scalar(select(func.count()).select_from(PayoutRequest)),
        )
    assert apply(scope)["state"] == "recorded"
    assert apply(scope)["state"] == "recorded"
    with factory() as db:
        rows = list(
            db.scalars(select(Observation).where(Observation.attempt_id == scope[4]))
        )
        row = next(r for r in rows if r.collection_id)
        assert "synthetic-private-evidence" not in row.encrypted_record
        raw = open_payload(row.encrypted_record, commissions.aad(row), cfg)
        assert b"synthetic-private-evidence" in raw
        assert refund_fees.collected(db, item_id) == minor_units(data["amount"])
        assert (
            db.scalar(
                select(func.count())
                .select_from(CommissionCollection)
                .where(CommissionCollection.item_id == item_id)
            )
            == 1
        )
        assert before == (
            db.scalar(select(func.count()).select_from(LedgerJournal)),
            db.scalar(select(func.count()).select_from(PayoutRequest)),
        )
        assert refund_fees.COLLECTION_AUTHORITY is None


def test_metadata_changes_do_not_duplicate_collection(scope):
    assert apply(scope)["state"] == "recorded"
    data = deepcopy(scope[-1])
    data["updatedAt"] = scope[-2].isoformat()
    assert apply(scope, data)["state"] == "recorded"
    with scope[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Observation)
                .where(Observation.attempt_id == scope[4])
            )
            == 2
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(CommissionCollection)
                .where(CommissionCollection.item_id == scope[3])
            )
            == 1
        )


def test_provider_collection_before_delayed_local_booking_is_valid(scope):
    with scope[0]() as db:
        item = db.get(LedgerItem, scope[3])
        paid_at = datetime.fromisoformat(item.terms["commission_locked_at"])
        assert paid_at < item.created_at
        collected = paid_at + (item.created_at - paid_at) / 2
    data = deepcopy(scope[-1])
    data["createdAt"] = collected.isoformat()
    assert apply(scope, data)["state"] == "recorded"


def test_reviewed_commission_blocks_voluntary_refund_quote_not_a_silent_deduction(
    scope,
):
    from api.modules.commerce import cancellations, refund_plans

    assert apply(scope)["state"] == "recorded"
    with scope[0].begin() as db:
        item = db.get(LedgerItem, scope[3])
        order = db.get(CheckoutOrder, item.order_id)
        result = cancellations.request(
            db,
            order.buyer_id,
            order.id,
            cancellations.Request(
                client_id=uuid4(),
                mode="cancel_now",
                reason="Synthetic cancellation",
                items=[{"item_id": item.id, "quantity": str(item.quantity)}],
            ),
            now=scope[-2],
        )
        source_id, oid = UUID(result["id"]), order.id
        plan = refund_plans.scope(db, order, "cancellation", source_id, now=scope[-2])
        assert plan["eligible"] and plan["retained_commission_minor"] > 0
    data = deepcopy(scope[-1])
    data["status"] = "reversed"
    assert apply(scope, data)["state"] == "review"
    with scope[0]() as db:
        plan = refund_plans.scope(
            db, db.get(CheckoutOrder, oid), "cancellation", source_id, now=scope[-2]
        )
        assert not plan["eligible"]
        assert "refund_fee_reconciliation_required" in plan["blockers"]


@pytest.mark.parametrize(
    "changes",
    [
        {"merchantId": True},
        {"merchantId": 999999999},
        {"environment": "live"},
        {"customerId": "c" * 24},
        {"transactionType": "escrow"},
        {"creditType": "debit"},
        {"escrowDetails": {"paymentToken": "PY_anotherstore"}},
        {"id": "bad"},
        {"createdAt": "2026-01-01T00:00:00Z"},
        {"createdAt": "2026-11-18T00:00:00"},
        {"amount": 1.25},
    ],
)
def test_wrong_account_token_unsafe_money_or_time_cannot_be_adopted(scope, changes):
    data = deepcopy(scope[-1])
    data.update(changes)
    with pytest.raises(CaptureNeedsReview):
        apply(scope, data)
    with scope[0]() as db:
        assert not db.scalar(
            select(Observation.id).where(Observation.attempt_id == scope[4])
        )
        assert not db.scalar(
            select(FinanceCase.id).where(FinanceCase.target_id == scope[4])
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "pending"},
        {"status": "failed"},
        {"status": "reversed"},
        {"currency": "USD"},
        {"amount": "0.01"},
        {"fee": "1.00"},
    ],
)
def test_correlated_but_unexpected_commission_is_preserved_and_held(scope, changes):
    data = deepcopy(scope[-1])
    data.update(changes)
    assert apply(scope, data)["state"] == "review"
    with scope[0]() as db:
        assert (
            db.scalar(
                select(Observation).where(Observation.attempt_id == scope[4])
            ).state
            == "review"
        )
        item = db.get(LedgerItem, scope[3])
        assert payouts.unresolved_store(
            db, db.get(CheckoutOrder, item.order_id).store_id
        )
        case = db.scalar(select(FinanceCase).where(FinanceCase.target_id == scope[4]))
        assert case.financial_hold
        with pytest.raises(ValueError, match="reconciliation"):
            refund_fees.collected(db, scope[3])


def test_reversal_keeps_historical_fact_but_blocks_new_fee_deductions(scope):
    assert apply(scope)["state"] == "recorded"
    data = deepcopy(scope[-1])
    data["status"] = "reversed"
    assert apply(scope, data)["state"] == "review"
    assert apply(scope)["state"] == "review"
    with scope[0]() as db:
        assert (
            db.scalar(
                select(CommissionCollection.amount_minor).where(
                    CommissionCollection.item_id == scope[3]
                )
            )
            > 0
        )
        with pytest.raises(ValueError):
            refund_fees.collected(db, scope[3])


def test_second_full_receipt_cannot_overcollect(scope):
    assert apply(scope)["state"] == "recorded"
    data = deepcopy(scope[-1])
    data.update(id="e" * 24, reference="CMSN-second")
    assert apply(scope, data)["state"] == "review"
    with scope[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(CommissionCollection)
                .where(CommissionCollection.item_id == scope[3])
            )
            == 1
        )


@pytest.mark.parametrize("commission_mode", ["waived"], indirect=True)
def test_provider_commission_cannot_override_real_waitlist_waiver(scope):
    data = deepcopy(scope[-1])
    data["amount"] = "0.01"
    assert apply(scope, data)["state"] == "review"
    with scope[0]() as db:
        assert db.get(LedgerItem, scope[3]).commission_minor == 0
        assert not db.scalar(
            select(CommissionCollection.id).where(
                CommissionCollection.item_id == scope[3]
            )
        )


def test_concurrent_duplicate_receipts_book_only_once(scope):
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: apply(scope)["state"], range(2))) == [
            "recorded",
            "recorded",
        ]
    with scope[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(CommissionCollection)
                .where(CommissionCollection.item_id == scope[3])
            )
            == 1
        )


def test_observations_are_immutable_and_encryption_failure_rolls_back(
    scope, monkeypatch
):
    def fail(*args):
        raise RuntimeError("synthetic encryption failure")

    with monkeypatch.context() as patch:
        patch.setattr(commissions, "seal", fail)
        with pytest.raises(RuntimeError):
            apply(scope)
    with scope[0]() as db:
        assert not db.scalar(
            select(CommissionCollection.id).where(
                CommissionCollection.item_id == scope[3]
            )
        )
    apply(scope)
    with scope[0]() as db:
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(
                update(Observation)
                .where(Observation.attempt_id == scope[4])
                .values(state="review")
            )


def test_existing_financial_hold_preserves_receipt_for_review(scope):
    from api.modules.commerce.finance_cases import open_case

    with scope[0].begin() as db:
        open_case(
            db, "settlement", scope[4], "synthetic_existing_hold", financial_hold=True
        )
    assert apply(scope)["state"] == "review"
    with scope[0]() as db:
        assert not db.scalar(
            select(CommissionCollection.id).where(
                CommissionCollection.item_id == scope[3]
            )
        )
        assert db.scalar(
            select(Observation.id).where(Observation.attempt_id == scope[4])
        )


def test_populated_commission_evidence_prevents_downgrade(scope):
    from importlib import import_module

    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory
    from sqlalchemy import text

    apply(scope)
    with pytest.raises(
        DBAPIError, match="Commission evidence requires explicit archival"
    ):
        # Exercise this financial guard, independent of later guarded migrations.
        with scope[0].begin() as db:
            with Operations.context(MigrationContext.configure(db.connection())):
                import_module(
                    "api.v1.database.migrations.versions.c03o20261118o_commission_observations"
                ).downgrade()
    with scope[0]() as db:
        assert (
            db.scalar(text("SELECT version_num FROM alembic_version"))
            == ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        )
        assert db.scalar(
            select(Observation.id).where(Observation.attempt_id == scope[4])
        )


class API:
    def __init__(self, data, *, fail=False):
        self.data, self.fail, self.calls = data, fail, 0

    async def transaction(self, reference, *, customer_id=None):
        self.calls += 1
        assert customer_id is None and reference == self.data["reference"]
        if self.fail:
            raise PaylukAPIUnavailable(retry_after=60)
        return CanonicalRecord(deepcopy(self.data))


def test_budgeted_canonical_merchant_read_and_disabled_gate(scope):
    factory, cfg, ref, _, _, now, data = scope
    api = API(data)
    with pytest.raises(ValueError):
        asyncio.run(
            commissions.reconcile(
                factory,
                ref,
                data["reference"],
                config=cfg.model_copy(update={"PAYLUK_STAGING_APPLY_ENABLED": False}),
                api=api,
                now=now,
            )
        )
    assert api.calls == 0
    result = asyncio.run(
        commissions.reconcile(
            factory, ref, data["reference"], config=cfg, api=api, now=now
        )
    )
    assert result == {
        "state": "recorded",
        "waived_commission_minor": 0,
        "amount_minor": minor_units(data["amount"]),
        "provider_write": False,
    }
    assert api.calls == 1
    result = asyncio.run(
        commissions.reconcile(
            factory, ref, data["reference"], config=cfg, api=api, now=now
        )
    )
    assert result["state"] == "deferred" and api.calls == 1


def test_provider_unavailability_cannot_create_commission(scope):
    factory, cfg, ref, _, _, now, data = scope
    api = API(data, fail=True)
    with pytest.raises(PaylukAPIUnavailable):
        asyncio.run(
            commissions.reconcile(
                factory, ref, data["reference"], config=cfg, api=api, now=now
            )
        )
    with factory() as db:
        assert not db.scalar(
            select(Observation.id).where(Observation.attempt_id == scope[4])
        )


@pytest.mark.parametrize("commission_mode", ["waived"], indirect=True)
def test_actual_waived_commission_creates_one_due_rebate_without_cash(scope):
    from api.modules.commerce.allocation import item_commission
    from api.modules.commerce.rebate_models import CommissionRebate
    from api.modules.commerce.rebates import summary
    from api.v1.app.store.models.store_model import Store
    data=deepcopy(scope[-1])
    with scope[0]() as db:
        attempt,item,expected=commissions.load(db,scope[2],scope[1])
        total=item_commission(expected.merchandise_minor,waiver_eligible=False)
        order=db.get(CheckoutOrder,attempt.order_id)
        owner=db.get(Store,order.store_id).owner_id
    data["amount"]=major_units(total)
    assert apply(scope,data)["state"]=="waiver_due"
    assert apply(scope,data)["state"]=="waiver_due"
    with scope[0]() as db:
        rows=list(db.scalars(select(CommissionRebate).where(CommissionRebate.attempt_id==scope[4])))
        assert len(rows)==1 and rows[0].amount_minor==total
        assert rows[0].state=="pending"
        assert summary(db,owner,merchant_id=scope[1].PAYLUK_MERCHANT_ID,environment="test")["pending_minor"]==str(total)
        assert summary(db,owner,merchant_id=scope[1].PAYLUK_MERCHANT_ID,environment="test")["automatic_payment_enabled"] is False
        assert not db.scalar(select(CommissionCollection.id).where(CommissionCollection.item_id==scope[3]))
    data["status"]="reversed"
    assert apply(scope,data)["state"]=="review"
    with scope[0]() as db:
        row=db.scalar(select(CommissionRebate).where(CommissionRebate.attempt_id==scope[4]))
        assert row.state=="review" and summary(db,owner,merchant_id=scope[1].PAYLUK_MERCHANT_ID,environment="test")["review_minor"]==str(total)

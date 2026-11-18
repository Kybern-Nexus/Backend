"""Signed intake, canonical verification and bound commission update application."""

# ruff: noqa: F401, F811
import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
import hashlib
import hmac

import pytest
from sqlalchemy import delete, func, select
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline
from api.infrastructure.payluk_api import CanonicalRecord
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_commission_models import (
    PaylukCommissionObservation as Observation,
)
from api.infrastructure import payluk_commission_updates as updates
from api.infrastructure.payluk_execution_models import (
    PaylukVerification as Verification,
)
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukWebhookIntake as Intake
from api.infrastructure.payluk_persistence import record_notification
from api.infrastructure.payluk_reconciliation import accept_event, process_event
from api.infrastructure.payluk_settlement_guard import backfill_settlements
from api.modules.commerce import payouts, refund_fees
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.orchestration_models import FinanceCase
from api.modules.commerce.refund_fee_models import CommissionCollection
from verification.test_payluk_commissions import (
    scope,
    apply,
    commission_mode,
    prepared,
    seller_order,
    capture,
    case,
    scenario,
    buyer_cart,
    chat,
    catalog,
    identity,
    work,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def delivery(scope, work):
    factory, config, _, _, _, now, original = scope
    config = config.model_copy(update={"PAYLUK_STAGING_WEBHOOK_ENABLED": True})
    ids = []

    def receive(status="reversed", *, changes=None, verify=True):
        data = deepcopy(original)
        data.update(environment="test", status=status)
        data.update(changes or {})
        event = "payment.commission." + status
        raw = canonical({"event": event, "data": data}).encode()
        signature = hmac.new(
            config.PAYLUK_SECRET_KEY.get_secret_value().encode(), raw, hashlib.sha512
        ).hexdigest()
        record_notification(factory, raw_body=raw, signature=signature, config=config)
        with factory() as db:
            intake = db.scalar(
                select(Intake).where(
                    Intake.event == event,
                    Intake.payload_digest
                    == hashlib.sha256(canonical(data).encode()).hexdigest(),
                    Intake.merchant_id == config.PAYLUK_MERCHANT_ID,
                )
            )
            ids.append(intake.id)
            if not verify:
                return intake.id
            verification = db.scalar(
                select(Verification).where(Verification.intake_id == intake.id)
            )
            queued = db.scalar(
                select(OutboxEvent).where(
                    OutboxEvent.event_type == "payluk.verify",
                    OutboxEvent.refs["verification_id"].astext == str(verification.id),
                )
            )
            vid, eid = verification.id, queued.id
        assert (
            jobs.consume(factory, eid, {"payluk.verify": accept_event}) == "completed"
        )

        class API:
            async def transaction(self, reference, *, customer_id=None):
                assert customer_id is None and reference == data["reference"]
                return CanonicalRecord(data)

        assert (
            asyncio.run(
                process_event(
                    factory,
                    eid,
                    config=config,
                    adapter=API(),
                    now=now + timedelta(seconds=1),
                )
            )
            == "verified"
        )
        return vid

    try:
        yield scope, config, receive
    finally:
        with factory.begin() as db:
            vids = list(
                db.scalars(
                    select(Verification.id).where(Verification.intake_id.in_(ids))
                )
            )
            if vids:
                refs = [str(v) for v in vids]
                work[2].update(
                    db.scalars(
                        select(OutboxEvent.id).where(
                            OutboxEvent.refs["verification_id"].astext.in_(refs)
                        )
                    )
                )
                work[3].update(
                    db.scalars(
                        select(PersistedDeadline.id).where(
                            PersistedDeadline.refs["verification_id"].astext.in_(refs)
                        )
                    )
                )
                db.execute(delete(Verification).where(Verification.id.in_(vids)))
            db.execute(delete(Intake).where(Intake.id.in_(ids)))


def sync(delivery, **kwargs):
    scope, config, _ = delivery
    with scope[0].begin() as db:
        return updates.sync(
            db, config=config, now=scope[-2] + timedelta(seconds=5), **kwargs
        )


def test_verified_reversal_holds_original_store_and_replays_once(delivery):
    scope, config, receive = delivery
    apply(scope)
    vid = receive()
    with scope[0]() as db:
        assert db.get(Verification, vid).canonical_resource_id == scope[-1]["id"]
    assert sync(delivery) == 1
    assert sync(delivery) == 0
    with scope[0]() as db:
        case = db.scalar(select(FinanceCase).where(FinanceCase.target_id == scope[4]))
        assert case.financial_hold
        item = db.get(LedgerItem, scope[3])
        assert payouts.unresolved_store(
            db, db.get(CheckoutOrder, item.order_id).store_id
        )
        with pytest.raises(ValueError):
            refund_fees.collected(db, item.id)
        assert (
            db.scalar(
                select(func.count())
                .select_from(CommissionCollection)
                .where(CommissionCollection.item_id == item.id)
            )
            == 1
        )


def test_unbound_verified_receipt_is_not_assigned(delivery):
    _, _, receive = delivery
    receive()
    assert sync(delivery) == 0


def test_early_reversal_blocks_later_fresh_success_booking(delivery):
    scope, _, receive = delivery
    receive()
    assert apply(scope)["state"] == "review"
    assert sync(delivery) == 1
    with scope[0]() as db:
        assert not db.scalar(
            select(CommissionCollection.id).where(
                CommissionCollection.item_id == scope[3]
            )
        )


def test_success_update_preserves_single_collection(delivery):
    scope, _, receive = delivery
    apply(scope)
    receive("success")
    assert sync(delivery) == 1
    assert sync(delivery) == 0
    with scope[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(CommissionCollection)
                .where(CommissionCollection.item_id == scope[3])
            )
            == 1
        )
        assert not db.scalar(
            select(FinanceCase.id).where(FinanceCase.target_id == scope[4])
        )


def test_unprojected_history_waits_for_authenticated_backfill(delivery):
    scope, config, receive = delivery
    vid = receive()
    with scope[0].begin() as db:
        db.get(Verification, vid).canonical_resource_id = None
    assert sync(delivery) == 0
    with pytest.raises(CaptureNeedsReview):
        apply(scope)
    with scope[0].begin() as db:
        assert backfill_settlements(db, config=config) >= 1
    assert apply(scope)["state"] == "review"


def test_corrupt_update_is_held_without_starving_later_sweeps(delivery):
    scope, _, receive = delivery
    apply(scope)
    vid = receive()
    with scope[0].begin() as db:
        db.get(Verification, vid).encrypted_canonical = "corrupt synthetic envelope"
    assert sync(delivery) == 1
    assert sync(delivery) == 0
    with scope[0]() as db:
        assert db.scalar(
            select(FinanceCase).where(FinanceCase.target_id == scope[4])
        ).financial_hold
        assert (
            db.scalar(
                select(func.count())
                .select_from(CommissionCollection)
                .where(CommissionCollection.item_id == scope[3])
            )
            == 1
        )


def test_missing_digest_enters_review_without_endless_retries(delivery):
    scope, _, receive = delivery
    apply(scope)
    vid = receive()
    with scope[0].begin() as db:
        db.get(Verification, vid).canonical_digest = None
    assert sync(delivery) == 1
    assert sync(delivery) == 0
    with scope[0]() as db:
        assert db.get(Verification, vid).state == "review"
        assert db.scalar(
            select(FinanceCase).where(FinanceCase.target_id == scope[4])
        ).financial_hold


def test_disabled_worker_preserves_update_until_reenabled(delivery):
    scope, config, receive = delivery
    apply(scope)
    receive()
    with scope[0].begin() as db:
        assert (
            updates.sync(
                db,
                config=config.model_copy(
                    update={"PAYLUK_STAGING_APPLY_ENABLED": False}
                ),
            )
            == 0
        )
    assert sync(delivery) == 1


def test_parallel_sweeps_do_not_duplicate_observations(delivery):
    scope, _, receive = delivery
    apply(scope)
    receive()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: sync(delivery), range(2)))
    assert sync(delivery) == 0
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


@pytest.mark.parametrize("limit", [0, 101, True])
def test_update_batch_is_bounded(delivery, limit):
    with pytest.raises(ValueError):
        sync(delivery, limit=limit)


def test_verified_update_fences_financial_reads_before_worker_runs(delivery):
    scope, _, receive = delivery
    apply(scope)
    receive("success")
    with scope[0]() as db:
        item = db.get(LedgerItem, scope[3])
        store = db.get(CheckoutOrder, item.order_id).store_id
        assert payouts.unresolved_store(db, store)
        assert refund_fees.recorded_total(db, item.id) > 0
        with pytest.raises(ValueError, match="update"):
            refund_fees.collected(db, item.id)
    assert sync(delivery) == 1
    with scope[0]() as db:
        assert refund_fees.collected(db, scope[3]) > 0
        assert not payouts.unresolved_store(db, store)


def test_update_outbox_inbox_and_effects_commit_once(delivery, monkeypatch):
    from pydantic import SecretStr
    from api.v1.utils.config import settings

    # Import the real worker registry without permitting an AMQP connection.
    # The actual task is consumed through the durable PostgreSQL consumer below.
    with monkeypatch.context() as patch:
        patch.setattr(settings, "BROKER_URL", SecretStr("amqp://127.0.0.1:1//"))
        from api.infrastructure.worker import handlers
    from api.infrastructure.jobs.models import InboxReceipt

    scope, config, receive = delivery
    apply(scope)
    vid = receive()
    assert handlers[updates.EVENT] is updates.accept_event
    with scope[0]() as db:
        eid = db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == updates.EVENT,
                OutboxEvent.refs["verification_id"].astext == str(vid),
            )
        )
    run = {
        updates.EVENT: lambda db, event: updates.accept_event(
            db, event, config=config, now=scope[-2] + timedelta(seconds=5)
        )
    }
    assert jobs.consume(scope[0], eid, run) == "completed"
    assert jobs.consume(scope[0], eid, run) == "completed"
    with scope[0]() as db:
        assert db.get(InboxReceipt, eid)
        assert db.scalar(
            select(FinanceCase).where(FinanceCase.target_id == scope[4])
        ).financial_hold
    assert sync(delivery) == 0


def test_failed_update_retries_without_acknowledging_or_partial_effects(
    delivery, monkeypatch
):
    from api.infrastructure.jobs.models import InboxReceipt

    scope, config, receive = delivery
    apply(scope)
    vid = receive()
    with scope[0]() as db:
        eid = db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == updates.EVENT,
                OutboxEvent.refs["verification_id"].astext == str(vid),
            )
        )
    run = {
        updates.EVENT: lambda db, event: updates.accept_event(
            db, event, config=config, now=scope[-2] + timedelta(seconds=5)
        )
    }

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic database execution failure")

    with monkeypatch.context() as patch:
        patch.setattr(updates, "apply_record", fail)
        assert jobs.consume(scope[0], eid, run) == "pending"
    with scope[0]() as db:
        assert not db.get(InboxReceipt, eid)
        assert not db.scalar(
            select(FinanceCase.id).where(FinanceCase.target_id == scope[4])
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(Observation)
                .where(Observation.attempt_id == scope[4])
            )
            == 1
        )
    assert (
        jobs.consume(scope[0], eid, run, now=scope[-2] + timedelta(seconds=10))
        == "completed"
    )
    assert sync(delivery) == 0


def test_reconciliation_sweep_repairs_projection_then_applies_update(
    delivery, monkeypatch
):
    from api.infrastructure import (
        payluk_reconciliation,
        payluk_sessions,
        payluk_escrows,
        payluk_capture_workflow,
    )

    scope, config, receive = delivery
    apply(scope)
    vid = receive()
    with scope[0].begin() as db:
        db.get(Verification, vid).canonical_resource_id = None
    # Isolate the unrelated recovery lanes; the actual projection repair and
    # commission reconciliation are exercised by the production sweep.
    for module, name in [
        (payluk_sessions, "recover_sessions"),
        (payluk_escrows, "recover_escrows"),
        (payluk_capture_workflow, "sweep_captures"),
    ]:
        monkeypatch.setattr(module, name, lambda *a, **k: 0)
    assert (
        payluk_reconciliation.sweep(
            scope[0], config, now=scope[-2] + timedelta(seconds=5)
        )
        >= 2
    )
    with scope[0]() as db:
        assert db.get(Verification, vid).canonical_resource_id == scope[-1]["id"]
        assert db.scalar(
            select(FinanceCase).where(FinanceCase.target_id == scope[4])
        ).financial_hold
    assert sync(delivery) == 0


def test_conflicting_signed_notification_keeps_known_commission_held(delivery):
    scope, _, receive = delivery
    apply(scope)
    receive("success")
    assert sync(delivery) == 1
    receive(
        "success",
        changes={"metadata": {"changed": "synthetic conflicting body"}},
        verify=False,
    )
    with scope[0]() as db:
        item = db.get(LedgerItem, scope[3])
        assert payouts.unresolved_store(
            db, db.get(CheckoutOrder, item.order_id).store_id
        )
        with pytest.raises(ValueError):
            refund_fees.collected(db, item.id)
    assert sync(delivery) == 0
    # A fresh successful lookup must not silently waive the known review.
    assert apply(scope)["state"] == "review"


def test_identical_notification_retry_does_not_rebook_or_create_review(delivery):
    scope, _, receive = delivery
    apply(scope)
    receive("success")
    assert sync(delivery) == 1
    receive("success")
    assert sync(delivery) == 0
    with scope[0]() as db:
        assert refund_fees.collected(db, scope[3]) > 0
        assert not db.scalar(
            select(FinanceCase.id).where(FinanceCase.target_id == scope[4])
        )

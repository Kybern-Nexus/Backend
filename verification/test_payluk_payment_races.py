"""Payluk capture commands exercise real stock and ledger transactions."""
# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import UUID, uuid4
from sqlalchemy import select, delete, func
import pytest
from verification.test_payluk_application import verified
from verification.test_payluk_capture_workflow import capture, case, scenario, prepared, buyer_cart, chat, catalog, identity, work, API, step
from verification.test_payluk_order_bindings import bind, quote, begin
from verification.test_marketplace_cart import body
from verification.test_fulfilment import command
from api.infrastructure.payluk_api import CanonicalRecord
from api.infrastructure.payluk_application import queue_application, accept_event, EVENT
from api.infrastructure.payluk_capture_workflow import start_capture
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint as Checkpoint, PaylukCaptureRead, PaylukCaptureApplication as Application
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
from api.infrastructure.jobs.models import OutboxEvent, InboxReceipt, PersistedDeadline, WorkReplayAudit
from api.infrastructure.jobs import service as jobs
from api.modules.commerce import orders, service, checkout, payments
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt, PaymentRecovery, PaymentReceipt, StockAllocation
from api.modules.commerce.ledger_models import LedgerJournal, LedgerEntry
from api.modules.catalog.models import CatalogVariant

pytestmark = pytest.mark.integration


@pytest.fixture
def competing(capture):
    ctx = capture[0]
    with ctx[0].begin() as db:
        db.get(CatalogVariant, body(ctx).variant_id).on_hand_base = 1
        cart = service.put_item(db, ctx[2], body(ctx, expected_revision=2))
        review = checkout.prepare(db, ctx[2], command(ctx, cart))
        order = orders.submit(db, ctx[2], UUID(review['id']), orders.Submit(client_id=uuid4()))
    attempt = begin(ctx, order, quote(order).model_copy(update={'provider': 'payluk'}))
    record = CanonicalRecord({**capture[2].data, 'id': 'd' * 24, 'paymentToken': 'PY_competing'})
    other = ctx, attempt, record, capture[3], capture[4]
    try:
        bind(other)
        with ctx[0].begin() as db:
            start_capture(db, ctx[2], attempt, config=other[3])
        yield other
    finally:
        with ctx[0].begin() as db:
            events = list(db.scalars(select(OutboxEvent.id).where(OutboxEvent.refs['attempt_id'].astext == str(attempt), OutboxEvent.event_type.like('payluk.capture%'))))
            for model in [Application, PaylukCaptureRead, Checkpoint]:
                db.execute(delete(model).where(model.attempt_id == attempt))
            db.execute(delete(PersistedDeadline).where(PersistedDeadline.refs['attempt_id'].astext == str(attempt), PersistedDeadline.event_type.like('payluk.capture%')))
            if events:
                for model in [WorkReplayAudit, InboxReceipt]:
                    db.execute(delete(model).where(model.event_id.in_(events)))
                db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
            db.execute(delete(PaylukEscrowDispatch).where(PaylukEscrowDispatch.attempt_id == attempt))
            db.execute(delete(PaylukOrderBinding).where(PaylukOrderBinding.attempt_id == attempt))


def queue(value, cfg, at):
    with value[0][0].begin() as db:
        row = queue_application(db, db.get(Checkpoint, value[1], with_for_update=True), config=cfg, now=at)
        return row.event_id


def consume(value, cfg, at, event):
    return jobs.consume(value[0][0], event, {EVENT: lambda db, msg: accept_event(db, msg, config=cfg, now=at)}, now=at)


def assert_balanced(db, attempts):
    journals = list(db.scalars(select(LedgerJournal).where(LedgerJournal.attempt_id.in_(attempts))))
    assert journals
    for journal in journals:
        assert journal.sealed
        entries = list(db.scalars(select(LedgerEntry).where(LedgerEntry.journal_id == journal.id)))
        assert sum(e.amount_minor for e in entries) == 0


def test_two_payluk_captures_for_last_unit_keep_loser_funds_in_recovery(capture, competing):
    cfg, first_at = verified(capture)
    api = API(competing)
    api.transaction_data['id'] = 'f' * 24
    assert step(competing, api, now=first_at + timedelta(seconds=10))['state'] == 'pending'
    assert step(competing, api)['state'] == 'verified'
    with capture[0][0]() as db:
        at = db.get(Checkpoint, competing[1]).verified_at + timedelta(seconds=1)
    events = [queue(value, cfg, at) for value in [capture, competing]]
    barrier = Barrier(2)
    def deliver(event):
        barrier.wait(timeout=10)
        return consume(capture, cfg, at, event)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(deliver, events))
    assert results == ['completed', 'completed']
    for event in events:
        assert consume(capture, cfg, at, event) == 'completed'
    with capture[0][0]() as db:
        attempts = [capture[1], competing[1]]
        assert sorted(db.get(PaymentAttempt, aid).state for aid in attempts) == ['confirmed', 'refund_required']
        assert sorted(db.get(Application, aid).state for aid in attempts) == ['applied', 'recovery']
        assert db.get(CatalogVariant, body(capture[0]).variant_id).on_hand_base == 0
        assert db.scalar(select(func.count()).select_from(StockAllocation).where(StockAllocation.order_id.in_([db.get(PaymentAttempt, aid).order_id for aid in attempts]))) == 1
        assert db.scalar(select(func.count()).select_from(PaymentRecovery).where(PaymentRecovery.attempt_id.in_(attempts), PaymentRecovery.kind == 'refund_required')) == 1
        loser = next(aid for aid in attempts if db.get(PaymentAttempt, aid).state == 'refund_required')
        assert_held_for_recovery(db, loser)
        assert_balanced(db, attempts)


def test_parallel_duplicate_deliveries_apply_one_capture_once(capture):
    cfg, at = verified(capture)
    event = queue(capture, cfg, at)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: consume(capture, cfg, at, event), range(2))) == ['completed', 'completed']
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'applied'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == capture[1])) == 1
        assert db.get(CatalogVariant, body(capture[0]).variant_id).on_hand_base == 9
        assert_balanced(db, [capture[1]])


def test_late_provider_funding_records_recovery_without_stock(capture):
    api = API(capture)
    with capture[0][0]() as db:
        attempt = db.get(PaymentAttempt, capture[1])
        paid = attempt.expires_at + timedelta(seconds=2)
        order_id = attempt.order_id
    api.escrow_data['paidAt'] = str(int(paid.timestamp()))
    assert step(capture, api, now=paid + timedelta(seconds=1))['state'] == 'pending'
    assert step(capture, api)['state'] == 'verified'
    with capture[0][0]() as db:
        at = db.get(Checkpoint, capture[1]).verified_at + timedelta(seconds=1)
    cfg = capture[3].model_copy(update={'PAYLUK_STAGING_APPLY_ENABLED': True})
    event = queue(capture, cfg, at)
    assert consume(capture, cfg, at, event) == 'completed'
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'recovery'
        assert db.get(PaymentAttempt, capture[1]).state == 'refund_required'
        assert db.get(CatalogVariant, body(capture[0]).variant_id).on_hand_base == 10
        assert db.get(CheckoutOrder, order_id).status != 'paid'
        assert_held_for_recovery(db, capture[1])
        assert_balanced(db, [capture[1]])


def assert_held_for_recovery(db, attempt_id):
    recovery = db.scalar(select(PaymentRecovery).where(PaymentRecovery.attempt_id == attempt_id))
    assert recovery and recovery.state == 'open' and recovery.amount_minor == 100000
    journals = list(db.scalars(select(LedgerJournal).where(LedgerJournal.attempt_id == attempt_id)))
    assert [j.kind for j in journals] == ['funding']
    entries = list(db.scalars(select(LedgerEntry).where(LedgerEntry.journal_id == journals[0].id)))
    assert {e.account: e.amount_minor for e in entries} == {'provider_clearing': 100000, 'provider_unallocated': -100000}


@pytest.mark.parametrize('reconciliation_ran', [False, True])
def test_timely_funding_verified_after_deadline_respects_order_lifecycle(capture, reconciliation_ran):
    api = API(capture)  # Funding time is inside the original payment window.
    with capture[0][0]() as db:
        due = db.get(PaymentAttempt, capture[1]).expires_at + timedelta(seconds=2)
    if reconciliation_ran:
        with capture[0][0].begin() as db:
            payments.reconcile_due(db, now=due)
            orders.expire_unpaid(db, now=due)
            attempt = db.get(PaymentAttempt, capture[1])
            assert db.get(CheckoutOrder, attempt.order_id).status == "payment_pending"
    assert step(capture, api, now=due)['state'] == 'pending'
    assert step(capture, api)['state'] == 'verified'
    with capture[0][0]() as db:
        at = db.get(Checkpoint, capture[1]).verified_at + timedelta(seconds=1)
    cfg = capture[3].model_copy(update={'PAYLUK_STAGING_APPLY_ENABLED': True})
    event = queue(capture, cfg, at)
    assert consume(capture, cfg, at, event) == 'completed'
    with capture[0][0]() as db:
        assert db.get(PaymentAttempt, capture[1]).state == 'confirmed'
        assert db.get(Application, capture[1]).state == 'applied'
        assert db.get(CatalogVariant, body(capture[0]).variant_id).on_hand_base == 9
        if reconciliation_ran:
            assert db.get(PaymentRecovery, (capture[1], "system:unconfirmed")).state == "resolved"
        assert_balanced(db, [capture[1]])

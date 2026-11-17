"""Synthetic Payluk snapshots exercise the real transactional coordinator."""
# ruff: noqa: F401
from datetime import timedelta
from sqlalchemy import select, func
import pytest
from api.infrastructure.payluk_application import apply_capture
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint as Checkpoint
from api.modules.commerce.payment_models import PaymentAttempt, PaymentReceipt
from api.modules.commerce.order_models import CheckoutOrder
from verification.test_payluk_capture_workflow import capture, case, scenario, prepared, buyer_cart, chat, catalog, identity, work, API, step

pytestmark = pytest.mark.integration


def verified(capture):
    api = API(capture)
    assert step(capture, api)['state'] == 'pending'
    assert step(capture, api)['state'] == 'verified'
    with capture[0][0]() as db:
        at = db.get(Checkpoint, capture[1]).verified_at + timedelta(seconds=1)
    return capture[3].model_copy(update={'PAYLUK_STAGING_APPLY_ENABLED': True}), at


def test_application_disabled_by_default(capture):
    cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        with pytest.raises(CaptureNeedsReview):
            apply_capture(db, capture[0][2], capture[1], config=capture[3], now=at)
        assert db.get(PaymentAttempt, capture[1]).state == 'created'


def test_verified_capture_coordinates_once(capture):
    cfg, at = verified(capture)
    for _ in range(2):
        with capture[0][0].begin() as db:
            apply_capture(db, capture[0][2], capture[1], config=cfg, now=at)
    with capture[0][0]() as db:
        attempt = db.get(PaymentAttempt, capture[1])
        assert attempt.state == 'confirmed'
        assert db.get(CheckoutOrder, attempt.order_id).status == 'paid'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == attempt.id)) == 1


def test_stale_capture_cannot_allocate(capture):
    cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        with pytest.raises(CaptureNeedsReview):
            apply_capture(db, capture[0][2], capture[1], config=cfg, now=at + timedelta(minutes=20))
        assert db.get(PaymentAttempt, capture[1]).state == 'created'


def test_ledger_failure_rolls_back_financial_effects(capture, monkeypatch):
    from api.modules.commerce import ledger
    cfg, at = verified(capture)
    def fail(*args, **kwargs):
        raise RuntimeError('synthetic ledger failure')
    monkeypatch.setattr(ledger, 'record_result', fail)
    with capture[0][0].begin() as db:
        with pytest.raises(RuntimeError, match='synthetic ledger failure'):
            apply_capture(db, capture[0][2], capture[1], config=cfg, now=at)
        assert db.get(PaymentAttempt, capture[1]).state == 'created'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == capture[1])) == 0


@pytest.mark.parametrize('state,status', [('OPENED', 'DISPUTED'), ('CLOSED', 'COMPLETED'), ('OPENED', 'CLAIMED')])
def test_unavailable_custody_never_allocates(capture, state, status):
    api = API(capture)
    api.escrow_data.update(state=state, status=status)
    step(capture, api)
    step(capture, api)
    cfg = capture[3].model_copy(update={'PAYLUK_STAGING_APPLY_ENABLED': True})
    with capture[0][0].begin() as db:
        row = db.get(Checkpoint, capture[1])
        at = row.updated_at + timedelta(seconds=1)
        with pytest.raises(CaptureNeedsReview):
            apply_capture(db, capture[0][2], capture[1], config=cfg, now=at)
        assert db.get(PaymentAttempt, capture[1]).state == 'created'


def test_durable_command_applies_atomically_and_replays(capture):
    from api.infrastructure.payluk_application import queue_application, accept_event, EVENT
    from api.infrastructure.payluk_capture_models import PaylukCaptureApplication as Application
    from api.infrastructure.jobs.models import OutboxEvent
    from api.infrastructure.jobs import service as jobs
    cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        cp = db.get(Checkpoint, capture[1], with_for_update=True)
        row = queue_application(db, cp, config=cfg, now=at)
        event_id = row.event_id
        assert queue_application(db, cp, config=cfg, now=at).event_id == event_id
        assert db.get(OutboxEvent, event_id).refs == {'attempt_id': str(capture[1])}
    handler = lambda db, event: accept_event(db, event, config=cfg, now=at)
    for _ in range(2):
        jobs.consume(capture[0][0], event_id, {EVENT: handler}, now=at)
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'applied'
        assert db.get(PaymentAttempt, capture[1]).state == 'confirmed'


def test_stale_worker_delivery_records_review(capture):
    from api.infrastructure.payluk_application import queue_application, accept_event
    from api.infrastructure.payluk_capture_models import PaylukCaptureApplication as Application
    from api.infrastructure.jobs.models import OutboxEvent
    cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        row = queue_application(db, db.get(Checkpoint, capture[1]), config=cfg, now=at)
        accept_event(db, db.get(OutboxEvent, row.event_id), config=cfg, now=at + timedelta(minutes=20))
        assert row.state == 'review'
        assert db.get(PaymentAttempt, capture[1]).state == 'created'


def test_verification_queues_application_only_when_enabled(capture):
    from api.infrastructure.payluk_capture_models import PaylukCaptureApplication as Application
    active = (*capture[:3], capture[3].model_copy(update={'PAYLUK_STAGING_APPLY_ENABLED': True}), capture[4])
    api = API(active)
    assert step(active, api)['state'] == 'pending'
    assert step(active, api)['state'] == 'verified'
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'queued'
        assert db.get(PaymentAttempt, capture[1]).state == 'created'


def test_worker_ledger_failure_keeps_command_retryable(capture, monkeypatch):
    from api.modules.commerce import ledger
    from api.infrastructure.payluk_application import queue_application, accept_event, EVENT
    from api.infrastructure.payluk_capture_models import PaylukCaptureApplication as Application
    from api.infrastructure.jobs.models import OutboxEvent, InboxReceipt
    from api.infrastructure.jobs import service as jobs
    cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        row = queue_application(db, db.get(Checkpoint, capture[1]), config=cfg, now=at)
        event_id = row.event_id
    original = ledger.record_result
    def fail(*args, **kwargs):
        raise RuntimeError('synthetic ledger failure')
    monkeypatch.setattr(ledger, 'record_result', fail)
    handler = lambda db, event: accept_event(db, event, config=cfg, now=at)
    assert jobs.consume(capture[0][0], event_id, {EVENT: handler}, now=at) == 'pending'
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'queued'
        assert db.get(PaymentAttempt, capture[1]).state == 'created'
        assert db.get(InboxReceipt, event_id) is None
        retry_at = db.get(OutboxEvent, event_id).available_at
    monkeypatch.setattr(ledger, 'record_result', original)
    assert jobs.consume(capture[0][0], event_id, {EVENT: handler}, now=retry_at) == 'completed'
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'applied'


def test_application_evidence_blocks_populated_downgrade(capture):
    import importlib
    from sqlalchemy.exc import DBAPIError
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from api.infrastructure.payluk_application import queue_application
    cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        queue_application(db, db.get(Checkpoint, capture[1]), config=cfg, now=at)
        migration = importlib.import_module('api.v1.database.migrations.versions.c02j20261114e_payluk_application')
        with pytest.raises(DBAPIError, match='decisions must be retained'):
            with db.begin_nested():
                with Operations.context(MigrationContext.configure(db.connection())):
                    migration.downgrade()


def test_disabled_worker_does_not_consume_application(capture):
    from api.infrastructure.payluk_application import queue_application, accept_event, EVENT
    from api.infrastructure.payluk_capture_models import PaylukCaptureApplication as Application
    from api.infrastructure.jobs.models import InboxReceipt
    from api.infrastructure.jobs import service as jobs
    cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        event_id = queue_application(db, db.get(Checkpoint, capture[1]), config=cfg, now=at).event_id
    handler = lambda db, event: accept_event(db, event, config=capture[3], now=at)
    assert jobs.consume(capture[0][0], event_id, {EVENT: handler}, now=at) == 'pending'
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'queued'
        assert db.get(InboxReceipt, event_id) is None


def test_application_metrics_are_scoped_and_bounded(capture):
    from api.infrastructure.payluk_application import queue_application
    from api.infrastructure.payluk_monitoring import snapshot
    cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        queue_application(db, db.get(Checkpoint, capture[1]), config=cfg, now=at)
        assert snapshot(db, cfg.PAYLUK_MERCHANT_ID, now=at)['application', 'queued'][0] == 1
        assert snapshot(db, cfg.PAYLUK_MERCHANT_ID + 1, now=at)['application', 'queued'][0] == 0


@pytest.mark.parametrize('status,event', [
    ('REFUNDED', 'escrow.refunded'), ('SPLIT', 'escrow.split'),
    ('ONGOING', 'escrow.refunded'), ('reversed', 'payment.escrow.reversed'),
])
@pytest.mark.parametrize('historical', [False, True])
def test_verified_adverse_settlement_prevents_capture(capture, status, event, historical):
    import hashlib
    import json
    from uuid import uuid4
    from api.infrastructure.payluk_crypto import seal
    from api.infrastructure.payluk_models import PaylukWebhookIntake
    from api.infrastructure.payluk_execution_models import PaylukVerification
    from api.infrastructure.payluk_order_models import PaylukOrderBinding
    cfg, at = verified(capture)
    db = capture[0][0]()
    try:
        binding = db.get(PaylukOrderBinding, capture[1])
        attempt = db.get(PaymentAttempt, capture[1])
        data = {'id': binding.escrow_id, 'status': status} if event.startswith('escrow.') else {
            'id': 'e' * 24, 'reference': attempt.reference, 'status': status}
        raw = json.dumps(data).encode()
        intake = PaylukWebhookIntake(id=uuid4(), merchant_id=cfg.PAYLUK_MERCHANT_ID,
            environment='test', event=event, semantic_key=uuid4().hex.ljust(64, '0'),
            payload_digest=hashlib.sha256(raw).hexdigest(), encrypted_payload='fixture-only', state='verified')
        db.add(intake)
        db.flush()
        proof = PaylukVerification(id=uuid4(), intake_id=intake.id, state='verified',
            canonical_digest=hashlib.sha256(raw).hexdigest())
        proof.encrypted_canonical = seal(raw,
            f'payluk:canonical:v1:{proof.id}:{intake.id}:{proof.canonical_digest}', cfg)
        from api.infrastructure.payluk_settlement_guard import project_settlement
        if not historical:
            project_settlement(proof, event, data)
        db.add(proof)
        db.flush()
        with pytest.raises(CaptureNeedsReview):
            apply_capture(db, capture[0][2], capture[1], config=cfg, now=at)
        if historical:
            from api.infrastructure.payluk_settlement_guard import backfill_settlements
            assert backfill_settlements(db, config=cfg, limit=1) == 1
            assert backfill_settlements(db, config=cfg, limit=1) == 0
            assert proof.settlement_projection_version == 1
            with pytest.raises(CaptureNeedsReview):
                apply_capture(db, capture[0][2], capture[1], config=cfg, now=at)
        assert db.get(PaymentAttempt, capture[1]).state == 'created'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(
            PaymentReceipt.attempt_id == capture[1])) == 0
    finally:
        db.rollback()
        db.close()


def test_indexed_guard_does_not_scan_unrelated_account_history(capture):
    from uuid import uuid4
    from api.infrastructure.payluk_models import PaylukWebhookIntake
    from api.infrastructure.payluk_execution_models import PaylukVerification
    from api.infrastructure.payluk_order_bindings import historical_expected
    from api.infrastructure.payluk_settlement_guard import ensure_no_adverse_settlement
    cfg, at = verified(capture)
    db = capture[0][0]()
    try:
        # Previously 1,001 account records stopped every attempt. These rows
        # must never be decrypted: they belong to unrelated commercial refs.
        proofs = []
        for _ in range(1001):
            intake = PaylukWebhookIntake(id=uuid4(), merchant_id=cfg.PAYLUK_MERCHANT_ID,
                environment='test', event='escrow.refunded', semantic_key=uuid4().hex.ljust(64, '0'),
                payload_digest='0' * 64, encrypted_payload='fixture-only', state='verified')
            db.add(intake)
            proofs.append(PaylukVerification(id=uuid4(), intake_id=intake.id, state='verified',
                canonical_digest='0' * 64, encrypted_canonical='unrelated-not-read',
                settlement_projection_version=1, settlement_adverse=1,
                settlement_escrow_id='f' * 24))
        db.flush()
        db.add_all(proofs)
        db.flush()
        expected = historical_expected(db, capture[0][2], capture[1], config=cfg)
        ensure_no_adverse_settlement(db, expected, config=cfg)
    finally:
        db.rollback()
        db.close()

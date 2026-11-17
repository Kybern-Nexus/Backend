"""Audited maintenance requests cannot fabricate funding or erase prior decisions."""
# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select, update, delete, func
from sqlalchemy.exc import DBAPIError
import pytest
from verification.test_payluk_capture_workflow import capture, case, scenario, prepared, buyer_cart, chat, catalog, identity, work, API, step
from verification.test_payluk_application import verified
from verification.test_payluk_payment_races import queue, consume
from api.infrastructure.payluk_review import request_reverification
from api.infrastructure.payluk_review_models import PaylukReverificationAudit as Audit
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint as Checkpoint, PaylukCaptureRead as Read, PaylukCaptureApplication as Application
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.modules.commerce.payment_models import PaymentAttempt, PaymentReceipt
from api.infrastructure.jobs.models import OutboxEvent

pytestmark = pytest.mark.integration


def reviewed(capture):
    cfg, at = verified(capture)
    cfg = cfg.model_copy(update={'PAYLUK_STAGING_REVIEW_ENABLED': True})
    event = queue(capture, cfg, at)
    assert consume(capture, cfg, at + timedelta(minutes=3), event) == 'completed'
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'review'
        generation = db.get(Checkpoint, capture[1]).generation
    return cfg, at + timedelta(minutes=3), generation


def request(capture, cfg, at, generation, command=None, **changes):
    with capture[0][0].begin() as db:
        row = request_reverification(db, capture[1], command_id=command or uuid4(), expected_generation=generation,
            operator_ref=changes.get('operator', 'synthetic-operator/change-1'),
            reason=changes.get('reason', 'stale_evidence'), config=cfg, now=at)
        return row.command_id, row.new_generation


def test_reverification_preserves_evidence_and_application_until_fresh_reads(capture):
    cfg, at, old = reviewed(capture)
    command = uuid4()
    result = request(capture, cfg, at, old, command)
    assert request(capture, cfg, at, old, command) == result
    with capture[0][0]() as db:
        cp = db.get(Checkpoint, capture[1])
        audit = db.get(Audit, command)
        assert cp.state == 'pending' and cp.generation != old and cp.attempts == 0
        assert audit.old_encrypted_evidence and audit.old_evidence_digest
        assert audit.old_application_state == 'review'
        assert db.get(Application, capture[1]).state == 'review'
        assert db.scalar(select(func.count()).select_from(Read).where(Read.attempt_id == capture[1])) == 2
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == capture[1])) == 0
    active = (*capture[:3], cfg, capture[4])
    api = API(active)
    assert step(active, api)['state'] == 'pending'
    assert step(active, api)['state'] == 'verified'
    with capture[0][0]() as db:
        cp = db.get(Checkpoint, capture[1]);app = db.get(Application, capture[1])
        assert app.state == 'queued' and app.generation == cp.generation
        assert app.event_id != db.get(Audit, command).old_application_event_id
        event = app.event_id
        apply_at = cp.verified_at + timedelta(seconds=1)
    assert consume(capture, cfg, apply_at, event) == 'completed'
    with capture[0][0]() as db:assert db.get(PaymentAttempt, capture[1]).state == 'confirmed'


def test_disabled_review_and_changed_command_cannot_reset(capture):
    cfg, at, generation = reviewed(capture)
    with pytest.raises(CaptureNeedsReview):request(capture, capture[3], at, generation)
    command = uuid4()
    request(capture, cfg, at, generation, command)
    with pytest.raises(CaptureNeedsReview):request(capture, cfg, at, generation, command, reason='provider_recovered')
    with pytest.raises(CaptureNeedsReview):request(capture, cfg, at, generation)


def test_concurrent_distinct_commands_only_reset_one_generation(capture):
    cfg, at, generation = reviewed(capture)
    def call(_):
        try:return request(capture, cfg, at, generation)[1]
        except CaptureNeedsReview:return None
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(call,range(2)))
    assert sum(value is not None for value in results) == 1


def test_financially_applied_capture_cannot_be_reopened(capture):
    cfg, at = verified(capture)
    event = queue(capture, cfg, at)
    assert consume(capture, cfg, at, event) == 'completed'
    with capture[0][0]() as db:generation=db.get(Checkpoint,capture[1]).generation
    with pytest.raises(CaptureNeedsReview):request(capture, cfg.model_copy(update={'PAYLUK_STAGING_REVIEW_ENABLED':True}), at, generation)


def test_audit_is_immutable_and_retained(capture):
    cfg, at, generation = reviewed(capture)
    command, _ = request(capture, cfg, at, generation)
    with capture[0][0].begin() as db:
        for statement in [update(Audit).where(Audit.command_id == command).values(reason='forged'), delete(Audit).where(Audit.command_id == command)]:
            with pytest.raises(DBAPIError, match='immutable'):
                with db.begin_nested():db.execute(statement)


def test_review_cycle_limit_is_bounded(capture):
    cfg, at, generation = reviewed(capture)
    cfg = cfg.model_copy(update={'PAYLUK_REVIEW_MAX_REVERIFICATIONS':1})
    request(capture, cfg, at, generation)
    active = (*capture[:3], cfg, capture[4]);api=API(active)
    step(active,api);step(active,api)
    with capture[0][0]() as db:
        cp=db.get(Checkpoint,capture[1]);later=cp.verified_at+timedelta(minutes=3);event=db.get(Application,capture[1]).event_id;generation=cp.generation
    consume(capture,cfg,later,event)
    with pytest.raises(CaptureNeedsReview):request(capture,cfg,later,generation)



@pytest.mark.parametrize('change', ['generation', 'operator', 'reason', 'charge_conflict'])
def test_unsafe_review_requests_do_not_queue_or_change_evidence(capture, change):
    cfg, at, generation = reviewed(capture)
    before_generation = generation
    values = {}
    if change == 'generation': generation = uuid4()
    elif change == 'operator': values['operator'] = 'bad operator@example.com'
    elif change == 'reason': values['reason'] = 'mark_paid'
    else:
        with capture[0][0].begin() as db:
            db.get(Checkpoint, capture[1]).state = 'review'
            db.get(Checkpoint, capture[1]).reason = 'charge_conflict'
    with pytest.raises(CaptureNeedsReview): request(capture, cfg, at, generation, **values)
    with capture[0][0]() as db:
        assert db.get(Checkpoint, capture[1]).generation == before_generation
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.attempt_id == capture[1])) == 0


def test_refund_recovery_cannot_be_reopened(capture):
    from api.v1.app.user.models.user_model import User
    cfg, at = verified(capture)
    event = queue(capture, cfg, at)
    with capture[0][0].begin() as db: db.get(User, capture[0][2]).is_active = False
    assert consume(capture, cfg, at, event) == 'completed'
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'recovery'
        generation = db.get(Checkpoint, capture[1]).generation
    with pytest.raises(CaptureNeedsReview):
        request(capture, cfg.model_copy(update={'PAYLUK_STAGING_REVIEW_ENABLED':True}), at, generation)


def test_populated_review_audit_blocks_downgrade(capture):
    import importlib
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    cfg, at, generation = reviewed(capture)
    request(capture, cfg, at, generation)
    migration=importlib.import_module('api.v1.database.migrations.versions.c03d20261117d_payluk_reverification')
    with capture[0][0].begin() as db:
        with pytest.raises(DBAPIError, match='must be retained'):
            with db.begin_nested():
                with Operations.context(MigrationContext.configure(db.connection())):
                    migration.downgrade()


def test_failed_request_rolls_back_audit_generation_and_command(capture, monkeypatch):
    from api.infrastructure import payluk_review
    cfg, at, generation = reviewed(capture)
    command=uuid4()
    original=payluk_review.jobs.enqueue
    def fail(*args, **kwargs): raise RuntimeError('synthetic queue failure')
    monkeypatch.setattr(payluk_review.jobs,'enqueue',fail)
    with pytest.raises(RuntimeError):request(capture,cfg,at,generation,command)
    with capture[0][0]() as db:
        assert db.get(Audit,command) is None
        assert db.get(Checkpoint,capture[1]).generation == generation
    monkeypatch.setattr(payluk_review.jobs,'enqueue',original)
    assert request(capture,cfg,at,generation,command)[0] == command


def test_a_failed_reverification_can_be_requested_again_without_losing_old_decision(capture):
    cfg, at, generation = reviewed(capture)
    request(capture, cfg, at, generation)
    active = (*capture[:3], cfg, capture[4])
    invalid = API(active)
    invalid.escrow_data['amount'] += 1
    assert step(active, invalid)['state'] == 'review'
    with capture[0][0]() as db:
        cp = db.get(Checkpoint, capture[1]); generation = cp.generation; at = cp.updated_at
    request(capture, cfg, at, generation)
    api = API(active)
    first = step(active, api)
    if first['state'] == 'deferred':
        assert api.calls == []
        first = step(active, api)
    assert first['state'] == 'pending'
    assert step(active, api)['state'] == 'verified'
    with capture[0][0]() as db:
        cp = db.get(Checkpoint, capture[1]); app = db.get(Application, capture[1])
        assert app.state == 'queued' and app.generation == cp.generation
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.attempt_id == capture[1])) == 2


def test_disabling_new_reviews_does_not_cancel_an_already_authorized_request(capture):
    cfg, at, generation = reviewed(capture)
    request(capture, cfg, at, generation)
    worker_cfg = cfg.model_copy(update={'PAYLUK_STAGING_REVIEW_ENABLED':False})
    active = (*capture[:3], worker_cfg, capture[4]); api = API(active)
    assert step(active,api)['state'] == 'pending'
    assert step(active,api)['state'] == 'verified'
    with capture[0][0]() as db:assert db.get(Application,capture[1]).state == 'queued'


def test_a_review_without_maintenance_authorization_cannot_be_requeued(capture):
    from api.infrastructure.payluk_application import queue_application
    cfg, at, _ = reviewed(capture)
    with capture[0][0].begin() as db:
        app = db.get(Application,capture[1]); previous = app.event_id
        assert queue_application(db,db.get(Checkpoint,capture[1]),config=cfg,now=at).event_id == previous
        assert app.state == 'review'



def test_idempotent_acknowledgement_still_requires_same_merchant_scope(capture):
    cfg, at, generation = reviewed(capture)
    command = uuid4()
    request(capture,cfg,at,generation,command)
    with pytest.raises(CaptureNeedsReview):
        request(capture,cfg.model_copy(update={'PAYLUK_MERCHANT_ID':43}),at,generation,command)

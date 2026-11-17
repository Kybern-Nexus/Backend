"""Real PostgreSQL capture checkpoints, safe GET recovery and private evidence."""
# ruff: noqa: F401
import asyncio
from datetime import timedelta
import hashlib
import importlib
import json
from uuid import uuid4
from sqlalchemy import select, delete, func
from sqlalchemy.exc import DBAPIError
import pytest
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow, OutboxEvent, InboxReceipt, PersistedDeadline, WorkReplayAudit
from verification.test_payluk_order_bindings import case, scenario, prepared, buyer_cart, chat, catalog, identity, work, bind
from verification.test_telemetry import signals
from api.infrastructure.payluk_api import CanonicalRecord, PaylukAPIUnavailable
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint as Checkpoint, PaylukCaptureRead as Read, PaylukCaptureApplication as Application
from api.infrastructure.payluk_capture_workflow import start_capture, step_capture, load_capture_evidence, process_event, accept_event, sweep_captures, discover
from api.infrastructure.payluk_execution_models import PaylukAPIBudget
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.modules.commerce.payment_models import PaymentAttempt, PaymentReceipt
from api.modules.commerce.order_models import CheckoutOrder
from api.v1.app.user.models.user_model import User

pytestmark=pytest.mark.integration


@pytest.fixture
def capture(case,request):
    bind(case);ctx,attempt,record,cfg,ids=case
    cfg=cfg.model_copy(update={'PAYLUK_STAGING_CAPTURE_ENABLED':True})
    with ctx[0].begin() as db:
        db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id==cfg.PAYLUK_MERCHANT_ID))
        if getattr(request,'param',True):start_capture(db,ctx[2],attempt,config=cfg)
    value=ctx,attempt,record,cfg,ids
    try:yield value
    finally:
        with ctx[0].begin() as db:
            events=list(db.scalars(select(OutboxEvent.id).where(OutboxEvent.refs['attempt_id'].astext==str(attempt),OutboxEvent.event_type.like('payluk.capture%'))))
            db.execute(delete(Application).where(Application.attempt_id==attempt))
            db.execute(delete(Read).where(Read.attempt_id==attempt))
            db.execute(delete(Checkpoint).where(Checkpoint.attempt_id==attempt))
            db.execute(delete(PersistedDeadline).where(PersistedDeadline.refs['attempt_id'].astext==str(attempt),PersistedDeadline.event_type.like('payluk.capture%')))
            if events:
                db.execute(delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events)))
                db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
                db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
            db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id==cfg.PAYLUK_MERCHANT_ID))


class API:
    def __init__(self,capture):
        self.case=capture;self.calls=[];self.error=None;self.before=None
        ctx,attempt,record,cfg,_=capture
        with ctx[0]() as db:
            a=db.get(PaymentAttempt,attempt)
            funded=a.created_at.replace(microsecond=0)+timedelta(seconds=1)
            self.escrow_data={**record.data,'status':'ONGOING','state':'OPENED','paidAt':str(int(funded.timestamp()))}
            self.transaction_data=dict(id='e'*24,reference=a.reference,transactionType='escrow',status='success',creditType='debit',currency='NGN',amount=self.escrow_data['amount'],fee=0,escrowDetails={'paymentToken':record.data['paymentToken']})
    async def escrow(self,token,*,customer_id):
        assert customer_id=='c'*24;return await self.read('escrow',self.escrow_data)
    async def transaction(self,reference,*,customer_id):
        assert customer_id=='b'*24;return await self.read('payment',self.transaction_data)
    async def read(self,phase,data):
        self.calls.append(phase)
        with self.case[0][0]() as db:
            assert db.get(Checkpoint,self.case[1]).state=='reading'
            assert db.get(PaylukAPIBudget,self.case[3].PAYLUK_MERCHANT_ID).lease_id
        if self.before:self.before()
        if self.error:raise self.error
        return CanonicalRecord(data)


def next_time(capture):
    with capture[0][0]() as db:return db.get(Checkpoint,capture[1]).next_at+timedelta(microseconds=1)


def step(capture,api,**values):
    return asyncio.run(step_capture(capture[0][0],capture[0][2],capture[1],config=capture[3],adapter=api,now=values.get('now',next_time(capture))))


def test_two_budgeted_checkpoints_verify_evidence_without_funding_order(capture):
    api=API(capture)
    assert step(capture,api)=={'state':'pending'}
    with capture[0][0]() as db:
        assert db.get(Checkpoint,capture[1]).phase=='payment'
        assert db.scalar(select(func.count()).select_from(Read).where(Read.attempt_id==capture[1]))==1
    assert step(capture,api)=={'state':'verified'}
    assert step(capture,api)=={'state':'verified'} and api.calls==['escrow','payment']
    with capture[0][0].begin() as db:
        row=db.get(Checkpoint,capture[1]);value=load_capture_evidence(db,capture[0][2],capture[1],config=capture[3],now=row.updated_at)
        assert value.charge_id=='e'*24 and value.amount_minor==100000
        assert capture[2].data['paymentToken'] not in row.encrypted_evidence
        assert db.get(PaymentAttempt,capture[1]).state=='created'
        assert db.get(CheckoutOrder,db.get(PaymentAttempt,capture[1]).order_id).status=='payment_pending'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id==capture[1]))==0


def test_shared_budget_deferral_preserves_phase_and_does_not_spend_read_attempt(capture):
    from api.infrastructure.payluk_budget import reserve
    with capture[0][0].begin() as db:reserve(db,capture[3])
    api=API(capture)
    assert step(capture,api,now=utcnow())['state']=='deferred' and api.calls==[]
    with capture[0][0]() as db:assert db.get(Checkpoint,capture[1]).attempts==0


def test_cancelled_get_recovers_same_phase_without_duplicate_mutation(capture):
    api=API(capture);api.error=asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):step(capture,api)
    with capture[0][0]() as db:late=db.get(Checkpoint,capture[1]).lease_until+timedelta(seconds=1)
    api.error=None
    assert step(capture,api,now=late)=={'state':'pending'}
    assert step(capture,api)=={'state':'verified'} and api.calls==['escrow','escrow','payment']


def test_pending_escrow_is_retained_and_rechecked_without_false_capture(capture):
    api=API(capture);api.escrow_data.update(status='PENDING',state='AWAITING_PAYMENT',paidAt=None)
    assert step(capture,api)=={'state':'pending'}
    with capture[0][0]() as db:
        row=db.get(Checkpoint,capture[1]);assert row.phase=='escrow' and row.reason=='awaiting_funding'
        assert db.scalar(select(func.count()).select_from(Read).where(Read.attempt_id==capture[1]))==1


@pytest.mark.parametrize('field,value',[('reference','mp-'+'f'*32),('amount',999),('currency','USD'),('status','reversed'),('creditType','credit')])
def test_wrong_payment_cannot_become_verified_evidence(capture,field,value):
    api=API(capture);step(capture,api);api.transaction_data[field]=value
    assert step(capture,api)=={'state':'review'}
    with capture[0][0].begin() as db:
        with pytest.raises(CaptureNeedsReview):load_capture_evidence(db,capture[0][2],capture[1],config=capture[3])


def test_stale_escrow_snapshot_restarts_generation_and_keeps_read_history(capture):
    api=API(capture);step(capture,api)
    with capture[0][0]() as db:
        old=db.get(Checkpoint,capture[1]).generation
        late=db.get(Checkpoint,capture[1]).updated_at+timedelta(seconds=capture[3].PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS+1)
    assert step(capture,api,now=late)=={'state':'pending'}
    assert api.calls==['escrow','escrow']
    with capture[0][0]() as db:
        assert db.get(Checkpoint,capture[1]).generation!=old
        assert db.scalar(select(func.count()).select_from(Read).where(Read.attempt_id==capture[1]))==2


def test_workflow_requires_committed_job_consumption_before_io(capture):
    api=API(capture)
    with capture[0][0]() as db:event=db.get(Checkpoint,capture[1]).delivery_event_id
    assert asyncio.run(process_event(capture[0][0],event,config=capture[3],adapter=api))=='irrelevant'
    assert jobs.consume(capture[0][0],event,{'payluk.capture':accept_event})=='completed'
    assert asyncio.run(process_event(capture[0][0],event,config=capture[3],adapter=api,now=next_time(capture)))=='pending'
    assert api.calls==['escrow']


def test_profile_changed_during_read_retains_original_funding_without_applying(capture):
    api=API(capture)
    def change():
        with capture[0][0].begin() as db:db.get(User,capture[0][2]).phone='08000000009'
    api.before=change
    assert step(capture,api)=={'state':'pending'}
    assert step(capture,api)=={'state':'verified'}
    with capture[0][0]() as db:
        assert db.get(PaymentAttempt,capture[1]).state=='created'
        with pytest.raises(CaptureNeedsReview):
            load_capture_evidence(db,capture[0][2],capture[1],config=capture[3])


def test_dead_delivery_is_not_automatically_replayed(capture):
    with capture[0][0].begin() as db:
        row=db.get(Checkpoint,capture[1]);db.get(OutboxEvent,row.delivery_event_id).status='dead'
    sweep_captures(capture[0][0],capture[3])
    with capture[0][0]() as db:assert db.get(Checkpoint,capture[1]).reason=='delivery_dead'


def test_capture_trace_and_metrics_do_not_export_payment_context(capture,signals):
    runtime,spans,_,reader=signals;api=API(capture);step(capture,api)
    runtime.traces.force_flush();text=str([s.to_json() for s in spans.get_finished_spans()])+str(reader.get_metrics_data())
    assert 'payluk.capture' in text and capture[2].data['paymentToken'] not in text
    assert api.transaction_data['reference'] not in text


def test_populated_checkpoint_blocks_downgrade_and_binding_deletion(capture,monkeypatch):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    migration=importlib.import_module('api.v1.database.migrations.versions.c02i20261114d_payluk_capture_checkpoints')
    with capture[0][0].begin() as db:
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                monkeypatch.setattr(migration,'op',Operations(MigrationContext.configure(db.connection())));migration.downgrade()
        with pytest.raises(DBAPIError):
            with db.begin_nested():db.execute(delete(PaylukOrderBinding).where(PaylukOrderBinding.attempt_id==capture[1]))


def test_conflicting_source_charge_requires_review_without_reusing_verified_evidence(capture):
    api=API(capture);step(capture,api);step(capture,api)
    with capture[0][0].begin() as db:
        row=start_capture(db,capture[0][2],capture[1],config=capture[3],source_charge_id='f'*24)
        assert row.state=='review' and row.reason=='charge_conflict'


def test_tampered_snapshot_cannot_be_used_for_payment_phase(capture):
    api=API(capture);step(capture,api)
    with capture[0][0].begin() as db:
        read=db.scalar(select(Read).where(Read.attempt_id==capture[1]));read.fetched_at=read.fetched_at+timedelta(seconds=1)
    assert step(capture,api)=={'state':'review'} and api.calls==['escrow']


def test_stale_verified_evidence_requires_new_review_before_application(capture):
    api=API(capture);step(capture,api);step(capture,api)
    with capture[0][0].begin() as db:
        row=db.get(Checkpoint,capture[1]);late=row.updated_at+timedelta(seconds=capture[3].PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS+1)
        with pytest.raises(CaptureNeedsReview):load_capture_evidence(db,capture[0][2],capture[1],config=capture[3],now=late)


@pytest.mark.parametrize('capture',[False],indirect=True)
def test_signed_payment_notification_canonical_verification_drives_two_capture_jobs(capture,monkeypatch):
    import hmac
    from api.infrastructure.payluk_persistence import record_notification
    from api.infrastructure.payluk_models import PaylukWebhookIntake
    from api.infrastructure.payluk_execution_models import PaylukVerification
    from api.infrastructure.payluk_reconciliation import accept_event as verify_accept, process_event as verify_provider
    from api.infrastructure.payluk_json import canonical
    from api.v1.utils import config as config_module
    ctx,attempt,_,cfg,_=capture
    cfg=cfg.model_copy(update={'PAYLUK_STAGING_WEBHOOK_ENABLED':True})
    monkeypatch.setattr(config_module,'settings',cfg)
    api=API(capture)
    data={**api.transaction_data,'customerId':'b'*24,'merchantId':cfg.PAYLUK_MERCHANT_ID,'environment':'test'}
    raw=json.dumps({'event':'payment.escrow.success','data':data}).encode()
    sig=hmac.new(cfg.PAYLUK_SECRET_KEY.get_secret_value().encode(),raw,hashlib.sha512).hexdigest()
    record_notification(ctx[0],raw_body=raw,signature=sig,config=cfg)
    intake_id=verification_id=None
    try:
        with ctx[0]() as db:
            intake=db.scalar(select(PaylukWebhookIntake).where(PaylukWebhookIntake.payload_digest==hashlib.sha256(canonical(data).encode()).hexdigest()))
            intake_id=intake.id
            verification=db.scalar(select(PaylukVerification).where(PaylukVerification.intake_id==intake_id));verification_id=verification.id
            event=db.scalar(select(OutboxEvent).where(OutboxEvent.event_type=='payluk.verify',OutboxEvent.refs['verification_id'].astext==str(verification_id)))
            verify_event=event.id
        assert jobs.consume(ctx[0],verify_event,{'payluk.verify':verify_accept})=='completed'
        class VerificationAPI:
            async def transaction(self,reference,*,customer_id):
                assert customer_id=='b'*24
                return CanonicalRecord(data)
        assert asyncio.run(verify_provider(ctx[0],verify_event,config=cfg,adapter=VerificationAPI()))=='verified'
        with ctx[0]() as db:
            hint=db.scalar(select(OutboxEvent).where(OutboxEvent.event_type=='payluk.capture.discover',OutboxEvent.refs['intake_id'].astext==str(intake_id)))
            hint_id=hint.id
        assert jobs.consume(ctx[0],hint_id,{'payluk.capture.discover':accept_event})=='completed'
        with ctx[0]() as db:
            row=db.get(Checkpoint,attempt);first=row.delivery_event_id
            quota=db.get(PaylukAPIBudget,cfg.PAYLUK_MERCHANT_ID);at=max(row.next_at,quota.next_at)+timedelta(microseconds=1)
            assert row.source_charge_id=='e'*24
        assert jobs.consume(ctx[0],first,{'payluk.capture':accept_event},now=at)=='completed'
        assert asyncio.run(process_event(ctx[0],first,config=cfg,adapter=api,now=at))=='pending'
        at=next_time(capture)
        with ctx[0]() as db:second=db.get(PersistedDeadline,db.get(Checkpoint,attempt).recovery_id).event_id
        jobs.promote_deadlines(ctx[0],now=at)
        assert jobs.consume(ctx[0],second,{'payluk.capture':accept_event},now=at)=='completed'
        assert asyncio.run(process_event(ctx[0],second,config=cfg,adapter=api,now=at))=='verified'
        with ctx[0]() as db:
            assert db.get(PaymentAttempt,attempt).state=='created'
            assert db.get(CheckoutOrder,db.get(PaymentAttempt,attempt).order_id).status=='payment_pending'
            assert api.calls==['escrow','payment']
    finally:
        if verification_id:
            with ctx[0].begin() as db:
                ids=list(db.scalars(select(OutboxEvent.id).where(
                    (OutboxEvent.refs['verification_id'].astext==str(verification_id)) | (OutboxEvent.refs['intake_id'].astext==str(intake_id)))))
                db.execute(delete(PaylukVerification).where(PaylukVerification.id==verification_id))
                db.execute(delete(PersistedDeadline).where(PersistedDeadline.refs['verification_id'].astext==str(verification_id)))
                db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(ids)))
                db.execute(delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(ids)))
                db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(ids)))
                db.execute(delete(PaylukWebhookIntake).where(PaylukWebhookIntake.id==intake_id))


def test_modified_verification_time_cannot_refresh_old_evidence(capture):
    api=API(capture);step(capture,api);step(capture,api)
    with capture[0][0].begin() as db:
        row=db.get(Checkpoint,capture[1]);row.verified_at+=timedelta(seconds=1)
    with capture[0][0].begin() as db:
        with pytest.raises(CaptureNeedsReview):load_capture_evidence(db,capture[0][2],capture[1],config=capture[3],now=next_time(capture))


def test_failed_read_limit_closes_checkpoint_without_unbounded_api_retries(capture):
    ctx,attempt,record,cfg,ids=capture
    limited=(ctx,attempt,record,cfg.model_copy(update={'PAYLUK_VERIFICATION_MAX_ATTEMPTS':1}),ids)
    api=API(capture);api.error=PaylukAPIUnavailable(retry_after=75)
    assert step(limited,api)=={'state':'review'}
    assert step(limited,api)=={'state':'review'} and api.calls==['escrow']


def test_changed_profile_before_consumed_job_can_read_only_original_bound_escrow(capture):
    api=API(capture)
    with capture[0][0].begin() as db:
        event=db.get(Checkpoint,capture[1]).delivery_event_id
        db.get(User,capture[0][2]).phone='08000000009'
    assert jobs.consume(capture[0][0],event,{'payluk.capture':accept_event})=='completed'
    assert asyncio.run(process_event(capture[0][0],event,config=capture[3],adapter=api,now=next_time(capture)))=='pending'
    assert api.calls==['escrow']
    with capture[0][0]() as db:assert db.get(PaymentAttempt,capture[1]).state=='created'

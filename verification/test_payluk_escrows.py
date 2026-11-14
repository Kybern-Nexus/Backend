"""Real PostgreSQL mutation fences, canonical read binding and shared quota."""
# ruff: noqa: F401
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import importlib
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import DBAPIError
from verification.test_telemetry import signals  # noqa: F401
from verification.test_payluk_order_bindings import case, scenario, prepared, buyer_cart, chat, catalog, identity, work
from api.infrastructure import payluk_budget as budget
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_api import CanonicalRecord, PaylukAPIUnavailable
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_escrows import dispatch_escrow, bind_created_escrow, recover_escrows
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
from api.infrastructure.payluk_execution_models import PaylukAPIBudget
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.modules.commerce.payment_models import PaymentAttempt

pytestmark=pytest.mark.integration


@pytest.fixture
def creation(case):
    factory=case[0][0];merchant=case[3].PAYLUK_MERCHANT_ID
    with factory.begin() as db:db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id==merchant))
    try:yield case
    finally:
        with factory.begin() as db:
            db.execute(delete(PaylukEscrowDispatch).where(PaylukEscrowDispatch.attempt_id==case[1]))
            db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id==merchant))


class API:
    def __init__(self,creation,*,error=None):
        self.creation=creation;self.posts=0;self.reads=0;self.error=error;self.before=None;self.read_error=None
        self.record=creation[2]
    async def create_standard(self,**args):
        self.posts+=1
        with self.creation[0][0]() as db:
            row=db.get(PaylukEscrowDispatch,self.creation[1]);quota=db.get(PaylukAPIBudget,self.creation[3].PAYLUK_MERCHANT_ID)
            assert row and row.state=='submitting' and quota.lease_id
        assert args['seller_id']=='c'*24 and args['max_delivery_days']==7
        assert args['purpose']==self.creation[2].data['purpose']
        assert 'mp-' not in args['purpose']
        if self.before:self.before()
        if self.error:raise self.error
        return self.record
    async def escrow(self,token,*,customer_id):
        self.reads+=1
        assert customer_id=='c'*24 and token==self.creation[2].data['paymentToken']
        if self.read_error:raise self.read_error
        return self.record


def create(creation,api,**changes):
    ctx,attempt,_,cfg,_=creation
    return asyncio.run(dispatch_escrow(ctx[0],ctx[2],attempt,max_delivery_days=changes.get('days',7),config=cfg,adapter=api,now=changes.get('now')))


def verify(creation,api,**changes):
    ctx,attempt,_,cfg,_=creation
    return asyncio.run(bind_created_escrow(ctx[0],ctx[2],attempt,config=cfg,adapter=api,now=changes.get('now')))


def due(creation):
    with creation[0][0]() as db:return db.get(PaylukAPIBudget,creation[3].PAYLUK_MERCHANT_ID).next_at+timedelta(microseconds=1)


def test_one_post_is_committed_before_io_and_canonical_get_is_separately_budgeted(creation):
    api=API(creation)
    assert create(creation,api)=={'state':'received'}
    assert create(creation,api)=={'state':'received'}
    assert verify(creation,api)['state']=='deferred' and api.reads==0
    assert verify(creation,api,now=due(creation))=={'state':'bound'}
    assert verify(creation,api)=={'state':'bound'}
    assert api.posts==1 and api.reads==1
    with creation[0][0]() as db:
        row=db.get(PaylukEscrowDispatch,creation[1]);assert creation[2].data['paymentToken'] not in row.encrypted_response
        assert db.get(PaylukOrderBinding,creation[1]) is not None
        assert db.get(PaymentAttempt,creation[1]).state=='created'


def test_busy_shared_worker_budget_does_not_consume_create_allowance(creation):
    factory=creation[0][0];cfg=creation[3];api=API(creation)
    with factory.begin() as db:lease,_=budget.reserve(db,cfg)
    assert create(creation,api)['state']=='deferred' and api.posts==0
    with factory() as db:assert db.get(PaylukEscrowDispatch,creation[1]) is None
    budget.release(factory,cfg,lease)
    assert create(creation,api,now=due(creation))=={'state':'received'} and api.posts==1


@pytest.mark.parametrize('error',[PaylukAPIUnavailable(retry_after=75),RuntimeError('PRIVATE_PROVIDER_BODY'),TimeoutError()])
def test_ambiguous_post_stays_unknown_never_reposts_and_applies_cooldown(creation,error):
    api=API(creation,error=error)
    assert create(creation,api)=={'state':'unknown'}
    assert create(creation,api)=={'state':'unknown'} and api.posts==1
    assert due(creation)>utcnow()+timedelta(seconds=50)


def test_cancelled_post_is_quarantined_by_sweeper_without_retry(creation):
    api=API(creation,error=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):create(creation,api)
    assert recover_escrows(creation[0][0],creation[3],now=utcnow()+timedelta(seconds=61))==1
    assert create(creation,api)=={'state':'unknown'} and api.posts==1


def test_inflight_concurrent_creation_never_posts_twice(creation):
    api=API(creation);entered=Event();release=Event()
    def wait():entered.set();assert release.wait(15)
    api.before=wait
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(create,creation,api);assert entered.wait(10)
        try:assert pool.submit(create,creation,api).result(timeout=10)=={'state':'submitting'}
        finally:release.set()
        assert first.result(timeout=10)=={'state':'received'}
    assert api.posts==1


def test_late_create_response_retained_for_unknown_claim_without_promotion(creation):
    api=API(creation)
    api.before=lambda:recover_escrows(creation[0][0],creation[3],now=utcnow()+timedelta(seconds=61))
    assert create(creation,api)=={'state':'unknown'}
    with creation[0][0]() as db:assert db.get(PaylukEscrowDispatch,creation[1]).encrypted_response
    assert create(creation,api)=={'state':'unknown'} and api.posts==1


def test_failed_get_can_retry_safely_but_never_repeats_post(creation):
    api=API(creation);create(creation,api);api.read_error=PaylukAPIUnavailable(retry_after=5)
    assert verify(creation,api,now=due(creation))=={'state':'received'}
    api.read_error=None
    assert verify(creation,api,now=due(creation))=={'state':'bound'}
    assert api.posts==1 and api.reads==2


@pytest.mark.parametrize('key,value',[('id','f'*24),('fee',1),('whoPays','buyer'),('isSeller',False),('amount',999),('maxDelivery',8),('maxDelivery',True),('deliveryTimeline','hours')])
def test_wrong_canonical_escrow_cannot_create_binding(creation,key,value):
    api=API(creation);create(creation,api)
    wrong=dict(api.record.data);wrong[key]=value;api.record=CanonicalRecord(wrong)
    assert verify(creation,api,now=due(creation))=={'state':'review'}
    with creation[0][0]() as db:assert db.get(PaylukOrderBinding,creation[1]) is None


def test_changed_delivery_terms_are_not_an_idempotent_replay(creation):
    api=API(creation);create(creation,api)
    with pytest.raises(CaptureNeedsReview):create(creation,api,days=8)
    assert api.posts==1


def test_stale_budget_release_cannot_clear_new_lease(creation):
    factory=creation[0][0];cfg=creation[3];now=utcnow()
    with factory.begin() as db:old,_=budget.reserve(db,cfg,now=now)
    with factory.begin() as db:new,_=budget.reserve(db,cfg,now=now+timedelta(seconds=61))
    assert not budget.release(factory,cfg,old,retry_after=75)
    with factory() as db:
        row=db.get(PaylukAPIBudget,cfg.PAYLUK_MERCHANT_ID)
        assert row.lease_id==new.token and row.next_at>now+timedelta(seconds=70)


def test_populated_create_fence_blocks_downgrade_and_attempt_deletion(creation,monkeypatch):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    api=API(creation);create(creation,api);factory=creation[0][0]
    migration=importlib.import_module('api.v1.database.migrations.versions.c02h20261114c_payluk_escrow_dispatch')
    with factory.begin() as db:
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                monkeypatch.setattr(migration,'op',Operations(MigrationContext.configure(db.connection())))
                migration.downgrade()
        with pytest.raises(DBAPIError):
            with db.begin_nested():db.execute(delete(PaymentAttempt).where(PaymentAttempt.id==creation[1]))
        assert db.get(PaylukEscrowDispatch,creation[1]).state=='received'


def test_request_budget_is_shared_with_checkout_session_submission(creation):
    from api.infrastructure.payluk_sessions import dispatch_session
    from api.infrastructure.payluk_checkout import CheckoutSession
    api=API(creation);create(creation,api);assert verify(creation,api,now=due(creation))=={'state':'bound'}
    class SDK:
        calls=0
        async def create_session(self,**values):self.calls+=1;return CheckoutSession('synthetic-session')
    sdk=SDK();ctx,attempt,_,cfg,_=creation
    assert asyncio.run(dispatch_session(ctx[0],ctx[2],attempt,config=cfg,adapter=sdk))['state']=='deferred'
    assert sdk.calls==0


def test_escrow_monitoring_is_scoped_and_exports_only_fixed_states(creation):
    from api.infrastructure.payluk_monitoring import snapshot
    api=API(creation,error=PaylukAPIUnavailable());create(creation,api)
    with creation[0][0]() as db:
        assert snapshot(db,creation[3].PAYLUK_MERCHANT_ID)['escrow','unknown'][0]==1
        assert snapshot(db,creation[3].PAYLUK_MERCHANT_ID+1)['escrow','unknown'][0]==0


def test_cancelled_canonical_get_can_resume_without_repeating_create(creation):
    api=API(creation);create(creation,api);api.read_error=asyncio.CancelledError()
    read_at=due(creation)
    with pytest.raises(asyncio.CancelledError):verify(creation,api,now=read_at)
    resume=read_at+timedelta(seconds=creation[3].PAYLUK_VERIFICATION_LEASE_SECONDS+1)
    assert recover_escrows(creation[0][0],creation[3],now=resume)==1
    api.read_error=None
    assert verify(creation,api,now=resume)=={'state':'bound'}
    assert api.posts==1 and api.reads==2


def test_canonical_read_attempt_limit_requires_review_without_another_post(creation):
    api=API(creation);create(creation,api);api.read_error=PaylukAPIUnavailable(retry_after=5)
    ctx,attempt,record,cfg,ids=creation
    limited=(ctx,attempt,record,cfg.model_copy(update={'PAYLUK_VERIFICATION_MAX_ATTEMPTS':1}),ids)
    assert verify(limited,api,now=due(creation))=={'state':'review'}
    assert verify(limited,api,now=due(creation))=={'state':'review'}
    assert api.posts==1 and api.reads==1


def test_changed_profile_during_create_keeps_response_for_review_only(creation):
    from api.v1.app.user.models.user_model import User
    api=API(creation)
    def change():
        with creation[0][0].begin() as db:db.get(User,creation[0][2]).phone='08000000009'
    api.before=change
    assert create(creation,api)=={'state':'review'}
    with creation[0][0]() as db:
        assert db.get(PaylukEscrowDispatch,creation[1]).encrypted_response
        assert db.get(PaylukOrderBinding,creation[1]) is None


def test_escrow_workflow_signals_do_not_export_provider_or_order_context(creation,signals):
    runtime,spans,_,reader=signals
    assert create(creation,API(creation))=={'state':'received'}
    runtime.traces.force_flush()
    exported=str([s.to_json() for s in spans.get_finished_spans()])+str(reader.get_metrics_data())
    assert 'payluk.escrow' in exported
    assert creation[2].data['paymentToken'] not in exported
    assert creation[2].data['purpose'] not in exported

"""Real PostgreSQL submission fences and failure recovery; no live provider calls."""
# ruff: noqa: F401
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import importlib
from threading import Event

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select, func
from sqlalchemy.exc import OperationalError, DBAPIError
from fastapi import HTTPException

from verification.test_telemetry import signals  # noqa: F401
from verification.test_payluk_order_bindings import case, scenario, prepared, buyer_cart, chat, catalog, identity, work, bind
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_checkout import CheckoutUnavailable, CheckoutSession
from api.infrastructure.payluk_sessions import dispatch_session, read_session, recover_sessions
from api.infrastructure.payluk_session_models import PaylukSessionDispatch
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_execution_models import PaylukAPIBudget
from api.modules.commerce.payment_models import PaymentAttempt
from api.v1.app.user.models.user_model import User

pytestmark=pytest.mark.integration


@pytest.fixture
def bound(case):
    bind(case)
    with case[0][0].begin() as db:db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id==case[3].PAYLUK_MERCHANT_ID))
    try:yield case
    finally:
        with case[0][0].begin() as db:
            db.execute(delete(PaylukSessionDispatch).where(PaylukSessionDispatch.attempt_id==case[1]))
            db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id==case[3].PAYLUK_MERCHANT_ID))


class Adapter:
    def __init__(self,bound,*,failure=None):
        self.bound=bound;self.failure=failure;self.calls=0;self.before=None
    async def create_session(self,**values):
        self.calls+=1
        ctx,attempt,_,_,_=self.bound
        with ctx[0]() as db:
            row=db.get(PaylukSessionDispatch,attempt)
            assert row and row.state=='submitting'
        assert values['reference'].startswith('mp-') and values['buyer_id']=='b'*24
        if self.before:self.before()
        if self.failure:raise self.failure
        return CheckoutSession('synthetic-private-session')


def dispatch(bound,adapter,**changes):
    ctx,attempt,_,cfg,_=bound
    return asyncio.run(dispatch_session(changes.get('factory',ctx[0]),ctx[2],attempt,config=changes.get('config',cfg),adapter=adapter,now=changes.get('now')))


def test_committed_claim_precedes_single_post_and_replays_return_encrypted_session(bound):
    adapter=Adapter(bound)
    assert dispatch(bound,adapter)=={'state':'created'}
    assert dispatch(bound,adapter)=={'state':'created'}
    assert adapter.calls==1
    ctx,attempt,_,cfg,_=bound
    with ctx[0].begin() as db:
        row=db.get(PaylukSessionDispatch,attempt)
        assert 'synthetic-private-session' not in row.encrypted_session
        value=read_session(db,ctx[2],attempt,config=cfg)
        assert value.session=='synthetic-private-session' and 'private-session' not in repr(value)
        assert db.get(PaymentAttempt,attempt).state=='created'


def test_concurrent_call_does_not_submit_while_first_caller_waits_for_provider(bound):
    adapter=Adapter(bound);entered=Event();release=Event()
    def wait():entered.set();assert release.wait(15)
    adapter.before=wait
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(dispatch,bound,adapter)
        assert entered.wait(10)
        try:assert pool.submit(dispatch,bound,adapter).result(timeout=10)=={'state':'submitting'}
        finally:release.set()
        assert first.result(timeout=10)=={'state':'created'}
    assert adapter.calls==1


@pytest.mark.parametrize('failure,state',[(CheckoutUnavailable(),'unknown'),(CheckoutUnavailable('merchant_inactive'),'rejected'),(TimeoutError('private-provider-body'),'unknown'),(RuntimeError('private-bank-body'),'unknown')])
def test_uncertainty_and_known_rejection_never_automatically_retry(bound,failure,state):
    adapter=Adapter(bound,failure=failure)
    assert dispatch(bound,adapter)=={'state':state}
    assert dispatch(bound,adapter)=={'state':state}
    assert adapter.calls==1


def test_process_cancellation_preserves_submission_fence_and_sweep_marks_unknown(bound):
    adapter=Adapter(bound,failure=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):dispatch(bound,adapter)
    ctx,attempt,_,cfg,_=bound
    with ctx[0]() as db:submitted=db.get(PaylukSessionDispatch,attempt).submitted_at
    assert recover_sessions(ctx[0],cfg,now=submitted+timedelta(seconds=cfg.PAYLUK_VERIFICATION_LEASE_SECONDS+1))==1
    assert dispatch(bound,adapter)=={'state':'unknown'}
    assert adapter.calls==1


def test_late_response_after_recovery_is_retained_but_never_promoted_or_reposted(bound):
    adapter=Adapter(bound);ctx,attempt,_,cfg,_=bound
    def expire():
        assert recover_sessions(ctx[0],cfg,now=utcnow()+timedelta(seconds=cfg.PAYLUK_VERIFICATION_LEASE_SECONDS+1))==1
    adapter.before=expire
    assert dispatch(bound,adapter)=={'state':'unknown'}
    with ctx[0].begin() as db:
        assert db.get(PaylukSessionDispatch,attempt).encrypted_session is not None
        with pytest.raises(CaptureNeedsReview):read_session(db,ctx[2],attempt,config=cfg)
    assert dispatch(bound,adapter)=={'state':'unknown'} and adapter.calls==1


def test_changed_profile_during_provider_request_stores_response_for_review_only(bound):
    adapter=Adapter(bound);ctx,attempt,_,cfg,_=bound
    def change():
        with ctx[0].begin() as db:db.get(User,ctx[2]).phone='08000000009'
    adapter.before=change
    assert dispatch(bound,adapter)=={'state':'review'}
    with ctx[0]() as db:assert db.get(PaylukSessionDispatch,attempt).encrypted_session is not None


def test_invalid_return_origin_fails_before_claim_or_network(bound):
    adapter=Adapter(bound)
    with pytest.raises(ValueError):dispatch(bound,adapter,config=bound[3].model_copy(update={'FRONTEND_URL':'http://untrusted.example'}))
    assert adapter.calls==0
    with bound[0][0]() as db:assert db.get(PaylukSessionDispatch,bound[1]) is None


def test_changed_return_origin_or_public_key_cannot_reuse_original_session(bound):
    adapter=Adapter(bound);assert dispatch(bound,adapter)=={'state':'created'}
    for changes in [{'FRONTEND_URL':'https://changed.example'},{'PAYLUK_PUBLIC_KEY':SecretStr('pk_test_changed')}]:
        cfg=bound[3].model_copy(update=changes)
        with pytest.raises(CaptureNeedsReview):dispatch(bound,adapter,config=cfg)
    assert adapter.calls==1


def test_other_user_and_expired_attempt_cannot_read_opaque_session(bound):
    adapter=Adapter(bound);dispatch(bound,adapter);ctx,attempt,_,cfg,_=bound
    with ctx[0].begin() as db:
        with pytest.raises(HTTPException):read_session(db,ctx[1],attempt,config=cfg)
        expiry=db.get(PaymentAttempt,attempt).expires_at
        with pytest.raises(CaptureNeedsReview):read_session(db,ctx[2],attempt,config=cfg,now=expiry+timedelta(seconds=1))


def test_response_commit_failure_leaves_durable_fence_and_cannot_trigger_another_post(bound):
    adapter=Adapter(bound);factory=bound[0][0]
    class Failure:
        calls=0
        def begin(self):
            self.calls+=1
            if self.calls==2:raise OperationalError('synthetic commit unavailable',{},Exception('synthetic'))
            return factory.begin()
    with pytest.raises(OperationalError):dispatch(bound,adapter,factory=Failure())
    assert dispatch(bound,adapter)=={'state':'submitting'} and adapter.calls==1


def test_malformed_provider_success_is_unknown_not_a_reusable_session(bound):
    class Invalid(Adapter):
        async def create_session(self,**values):
            await super().create_session(**values)
            return {'session':'untrusted-shape'}
    adapter=Invalid(bound)
    assert dispatch(bound,adapter)=={'state':'unknown'} and adapter.calls==1


def test_populated_dispatch_blocks_migration_downgrade_and_binding_deletion(bound,monkeypatch):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    dispatch(bound,Adapter(bound));ctx,attempt,_,_,_=bound
    migration=importlib.import_module('api.v1.database.migrations.versions.c02g20261114b_payluk_session_dispatch')
    with ctx[0].begin() as db:
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                monkeypatch.setattr(migration,'op',Operations(MigrationContext.configure(db.connection())))
                migration.downgrade()
        with pytest.raises(DBAPIError):
            with db.begin_nested():db.execute(delete(PaylukOrderBinding).where(PaylukOrderBinding.attempt_id==attempt))
        assert db.get(PaylukSessionDispatch,attempt).state=='created'


def test_response_from_old_claim_cannot_overwrite_different_claim(bound):
    from uuid import uuid4
    adapter=Adapter(bound);ctx,attempt,_,_,_=bound
    def change_claim():
        with ctx[0].begin() as db:
            row=db.get(PaylukSessionDispatch,attempt);row.claim_id=uuid4();row.state='unknown'
    adapter.before=change_claim
    assert dispatch(bound,adapter)=={'state':'review'}
    with ctx[0]() as db:assert db.get(PaylukSessionDispatch,attempt).encrypted_session is None


def test_bounded_monitoring_reports_uncertain_sessions_without_private_labels(bound):
    from api.infrastructure.payluk_monitoring import snapshot
    adapter=Adapter(bound,failure=CheckoutUnavailable());assert dispatch(bound,adapter)=={'state':'unknown'}
    ctx,_,_,cfg,_=bound
    with ctx[0]() as db:
        values=snapshot(db,cfg.PAYLUK_MERCHANT_ID)
        assert values['session','unknown'][0]==1
        assert all(set(key)<=set(['intake','verification','session','pending','ignored','queued','running','retry','review','dead','expired_lease','submitting','created','unknown','rejected','expired_claim','escrow','received','verifying','bound','expired_read','capture','reading','verified','application','applied','recovery','settlement_poll','ready']) for key in values)
        assert snapshot(db,cfg.PAYLUK_MERCHANT_ID+1)['session','unknown'][0]==0


def test_session_traces_and_duration_do_not_export_opaque_context(bound,signals):
    runtime,spans,_,reader=signals
    assert dispatch(bound,Adapter(bound))=={'state':'created'}
    runtime.traces.force_flush()
    finished=spans.get_finished_spans()
    assert any(s.name=='payluk.session' for s in finished)
    metrics=reader.get_metrics_data()
    assert 'payluk.session' in str(metrics)
    text=str([(s.name,dict(s.attributes)) for s in finished])+str(metrics)
    assert 'synthetic-private-session' not in text and bound[2].data['paymentToken'] not in text
    assert bound[0][2].hex not in text

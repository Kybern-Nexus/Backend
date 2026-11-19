"""Internal, default-gated session dispatch with a committed one-POST fence.

No HTTP endpoint calls this. Provider escrow creation, account request budgeting,
financial-policy acceptance and order funding bridge remain separate gates.
"""
import asyncio
import hashlib
import json
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from api.infrastructure import payluk_budget as budget
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_checkout import (
    CheckoutSession,
    CheckoutUnavailable,
    StagingCheckout,
    return_origin_scope,
)
from api.infrastructure.payluk_crypto import open_payload, seal
from api.infrastructure.payluk_order_bindings import credential_scope, load_expected
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_persistence import staging_config
from api.infrastructure.payluk_session_models import PaylukSessionDispatch
from api.infrastructure.telemetry import observed_async
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt


def command_digest(binding, expected, config):
    origin=config.FRONTEND_URL.rstrip('/')
    return_origin_scope(origin)
    body={'binding_digest':binding.context_digest,'credential_scope':binding.credential_scope,
          'checkout_origin':config.PAYLUK_CHECKOUT_BASE_URL,'reference':expected.reference,
          'public_key_digest':hashlib.sha256(config.PAYLUK_PUBLIC_KEY.get_secret_value().encode()).hexdigest(),
          'return_url':origin+'/orders'}
    return hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()


def aad(row):
    return f'payluk:session:v1:{row.attempt_id}:{row.claim_id}:{row.command_digest}'


def recover_sessions(factory,config,*,limit=25,now=None):
    """Expired claims become unknown, never eligible for automatic POST retry."""
    if not config.PAYLUK_STAGING_RECONCILIATION_ENABLED:
        return 0
    scope=credential_scope(config);now=now or utcnow()
    with factory.begin() as db:
        rows=list(db.scalars(select(PaylukSessionDispatch).join(PaylukOrderBinding).where(
            PaylukOrderBinding.environment==provider_environment(config),PaylukOrderBinding.merchant_id==config.PAYLUK_MERCHANT_ID,
            PaylukOrderBinding.credential_scope==scope,PaylukSessionDispatch.state=='submitting',
            PaylukSessionDispatch.submitted_at<=now-timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS)
        ).order_by(PaylukSessionDispatch.submitted_at).limit(limit).with_for_update(of=PaylukSessionDispatch,skip_locked=True)))
        for row in rows:row.state,row.updated_at='unknown',now
        return len(rows)


@observed_async("payluk.session")
async def dispatch_session(factory,buyer_id,attempt_id,*,config,adapter=None,now=None):
    """Only persisted backend context can submit; duplicate callers never POST.

    Timeout, cancellation, process death and ambiguous responses preserve the claim.
    Even a known merchant rejection requires explicit review, not a blind retry.
    """
    provider=staging_config(config,'PAYLUK_STAGING_RECONCILIATION_ENABLED')
    now=now or utcnow()
    with factory.begin() as db:
        expected=load_expected(db,buyer_id,attempt_id,config=config)
        binding=db.get(PaylukOrderBinding,attempt_id)
        digest=command_digest(binding,expected,config)
        attempt=db.get(PaymentAttempt,attempt_id)
        order=db.get(CheckoutOrder,attempt.order_id)
        if attempt.expires_at<=now or attempt.state not in {'created','pending','unknown'} or order.status!='payment_pending':
            raise CaptureNeedsReview()
        old=db.get(PaylukSessionDispatch,attempt_id)
        if old:
            if old.command_digest!=digest:
                raise CaptureNeedsReview()
            if old.state=='submitting' and old.submitted_at<=now-timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS):
                old.state,old.updated_at='unknown',now
            return {'state':old.state}
        lease,due=budget.reserve(db,config,now=now)
        if lease is None:return {'state':'deferred','not_before':due.isoformat()}
        claim=uuid4()
        db.add(PaylukSessionDispatch(attempt_id=attempt_id,claim_id=claim,command_digest=digest,state='submitting',
            submitted_at=now,updated_at=now,expires_at=attempt.expires_at))
    # Above transaction is committed before any external request is made.
    owned=adapter is None
    client=adapter or StagingCheckout(provider,return_origin=config.FRONTEND_URL.rstrip('/'))
    state,session,cooldown='unknown',None,60
    try:
        candidate=await asyncio.wait_for(client.create_session(token=expected.token,buyer_id=expected.buyer_id,
            reference=expected.reference,redirect_url=config.FRONTEND_URL.rstrip('/')+'/orders'),
            timeout=config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS)
        if not isinstance(candidate,CheckoutSession) or not isinstance(candidate.session,str) or not 1<=len(candidate.session)<=16384:
            raise CheckoutUnavailable()
        session=candidate
        state,cooldown='created',0
    except CheckoutUnavailable as error:
        state='rejected' if error.code=='merchant_inactive' else 'unknown'
        if state=='rejected':cooldown=0
    except Exception:
        # No exception body, request or session enters a public response/audit.
        state='unknown'
    finally:
        try:budget.release(factory,config,lease,retry_after=cooldown)
        finally:
            if owned:await client.close()
    finished=utcnow()
    with factory.begin() as db:
        # Match the order -> attempt -> dispatch lock order used by new callers.
        stub=db.get(PaymentAttempt,attempt_id)
        db.scalar(select(CheckoutOrder).where(CheckoutOrder.id==stub.order_id).with_for_update())
        db.scalar(select(PaymentAttempt).where(PaymentAttempt.id==attempt_id).with_for_update())
        row=db.get(PaylukSessionDispatch,attempt_id,with_for_update=True,populate_existing=True)
        if row.claim_id!=claim:
            return {'state':'review'}
        if row.state!='submitting':
            # Keep an opaque known response for manual recovery after a stale
            # claim, without promoting it or enabling another submission.
            if session is not None and row.encrypted_session is None and row.state in {'unknown','review'}:
                row.encrypted_session=seal(session.session.encode(),aad(row),config)
            return {'state':row.state}
        try:
            current=load_expected(db,buyer_id,attempt_id,config=config)
            if command_digest(db.get(PaylukOrderBinding,attempt_id),current,config)!=digest:
                state='review'
        except (CaptureNeedsReview,HTTPException):
            state='review'
        if session is not None:row.encrypted_session=seal(session.session.encode(),aad(row),config)
        row.state,row.updated_at=state,finished
        return {'state':state}


def read_session(db,buyer_id,attempt_id,*,config,now=None):
    """Private transport value, never a public DTO; only current owner can read."""
    expected=load_expected(db,buyer_id,attempt_id,config=config)
    binding=db.get(PaylukOrderBinding,attempt_id)
    row=db.get(PaylukSessionDispatch,attempt_id)
    if (not row or row.state!='created' or row.expires_at<=(now or utcnow())
        or row.command_digest!=command_digest(binding,expected,config)):
        raise CaptureNeedsReview()
    attempt=db.get(PaymentAttempt,attempt_id)
    if attempt.state not in {'created','pending','unknown'} or db.get(CheckoutOrder,attempt.order_id).status!='payment_pending':
        raise CaptureNeedsReview()
    return CheckoutSession(open_payload(row.encrypted_session,aad(row),config).decode())

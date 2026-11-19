"""Internal staging escrow create fence and separately budgeted canonical binding.

No HTTP/automatic dispatch entry point exists. Single-line, zero-delivery/zero-tax
scope only; fee/waiver/refund/receipt policy acceptance is still required.
"""
import asyncio
import hashlib
import json
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from api.infrastructure import payluk_budget as budget
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import (
    CanonicalRecord,
    PaylukAPIUnavailable,
    StagingAPI,
    identifier,
    payment_token,
)
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_crypto import open_payload, seal
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_order_bindings import (
    bind_attempt,
    commercial_context,
    credential_scope,
    escrow_purpose,
    load_expected,
    locked_attempt,
)
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_persistence import staging_config
from api.infrastructure.telemetry import observed_async
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt


def aad(row):
    return f'payluk:escrow-create:v1:{row.attempt_id}:{row.claim_id}:{row.credential_scope}:{row.command_digest}'


def digest(terms,scope,days):
    return hashlib.sha256(canonical({'terms':terms,'scope':scope,'max_delivery_days':days}).encode()).hexdigest()


def current(db,buyer_id,attempt_id,config,days):
    scope=credential_scope(config)
    attempt,order=locked_attempt(db,buyer_id,attempt_id)
    _,terms=commercial_context(db,attempt,order,config)
    if type(days) is not int or not 1<=days<=365 or terms['delivery_minor']!=0 or terms['merchandise_minor']<config.PAYLUK_STANDARD_MINIMUM_MINOR:
        raise CaptureNeedsReview()
    terms={**terms,'purpose':escrow_purpose(order)}
    return attempt,order,terms,scope,digest(terms,scope,days)


def finish_lock(db,attempt_id):
    stub=db.get(PaymentAttempt,attempt_id)
    db.scalar(select(CheckoutOrder).where(CheckoutOrder.id==stub.order_id).with_for_update())
    db.scalar(select(PaymentAttempt).where(PaymentAttempt.id==attempt_id).with_for_update())
    return db.get(PaylukEscrowDispatch,attempt_id,with_for_update=True,populate_existing=True)


def recover_escrows(factory,config,*,now=None,limit=25):
    if not config.PAYLUK_STAGING_RECONCILIATION_ENABLED:return 0
    scope=credential_scope(config);now=now or utcnow()
    from sqlalchemy import and_, or_
    with factory.begin() as db:
        rows=list(db.scalars(select(PaylukEscrowDispatch).where(
            PaylukEscrowDispatch.environment==provider_environment(config),PaylukEscrowDispatch.merchant_id==config.PAYLUK_MERCHANT_ID,
            PaylukEscrowDispatch.credential_scope==scope,
            or_(and_(PaylukEscrowDispatch.state=='submitting',PaylukEscrowDispatch.submitted_at<=now-timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS)),
                and_(PaylukEscrowDispatch.state=='verifying',PaylukEscrowDispatch.read_until<=now))
        ).order_by(PaylukEscrowDispatch.updated_at).limit(limit).with_for_update(skip_locked=True)))
        for row in rows:
            row.state='unknown' if row.state=='submitting' else 'received'
            row.read_claim=row.read_until=None;row.updated_at=now
        return len(rows)


@observed_async('payluk.escrow')
async def dispatch_escrow(factory,buyer_id,attempt_id,*,max_delivery_days,config,adapter=None,now=None):
    provider=staging_config(config,'PAYLUK_STAGING_RECONCILIATION_ENABLED');now=now or utcnow()
    with factory.begin() as db:
        attempt,order,terms,scope,command=current(db,buyer_id,attempt_id,config,max_delivery_days)
        row=db.get(PaylukEscrowDispatch,attempt_id)
        if row:
            if row.credential_scope!=scope or row.command_digest!=command:raise CaptureNeedsReview()
            if row.state=='submitting' and row.submitted_at<=now-timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS):
                row.state,row.updated_at='unknown',now
            return {'state':row.state}
        if (db.get(PaylukOrderBinding,attempt_id) or attempt.state not in {'created','pending','unknown'}
            or order.status!='payment_pending' or attempt.expires_at<=now):raise CaptureNeedsReview()
        lease,due=budget.reserve(db,config,now=now)
        if lease is None:return {'state':'deferred','not_before':due.isoformat()}
        claim=uuid4()
        db.add(PaylukEscrowDispatch(attempt_id=attempt_id,merchant_id=config.PAYLUK_MERCHANT_ID,environment=provider_environment(config),
            credential_scope=scope,command_digest=command,claim_id=claim,state='submitting',max_delivery_days=max_delivery_days,
            read_attempts=0,submitted_at=now,updated_at=now))
    owned=adapter is None;api=adapter or StagingAPI(provider)
    state,encoded,cooldown='unknown',None,0
    try:
        try:
            record=await asyncio.wait_for(api.create_standard(seller_id=terms['seller_id'],amount_minor=terms['merchandise_minor'],
                purpose=terms['purpose'],max_delivery_days=max_delivery_days),config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS)
            if not isinstance(record,CanonicalRecord) or not isinstance(record.data,dict):raise CaptureNeedsReview()
            encoded=canonical(record.data)
            identifier(record.data.get('id'));payment_token(record.data.get('paymentToken'))
            state='received'
        except PaylukAPIUnavailable as error:cooldown=error.retry_after
        except (CaptureNeedsReview,ValueError,TypeError):state='review'
        except Exception:cooldown=60
        with factory.begin() as db:
            row=finish_lock(db,attempt_id)
            if row.claim_id!=claim:return {'state':'review'}
            if encoded is not None and row.encrypted_response is None:
                row.encrypted_response=seal(encoded.encode(),aad(row),config)
            if row.state!='submitting':return {'state':row.state}
            try:
                if current(db,buyer_id,attempt_id,config,max_delivery_days)[4]!=command:state='review'
            except (ValueError,HTTPException):state='review'
            row.state,row.updated_at=state,utcnow()
            return {'state':state}
    finally:
        try:budget.release(factory,config,lease,retry_after=cooldown)
        finally:
            if owned:await api.close()


@observed_async('payluk.escrow')
async def bind_created_escrow(factory,buyer_id,attempt_id,*,config,adapter=None,now=None):
    provider=staging_config(config,'PAYLUK_STAGING_RECONCILIATION_ENABLED');now=now or utcnow()
    with factory.begin() as db:
        attempt,order=locked_attempt(db,buyer_id,attempt_id)
        row=db.get(PaylukEscrowDispatch,attempt_id,with_for_update=True)
        if not row or row.credential_scope!=credential_scope(config):raise CaptureNeedsReview()
        if row.state=='bound':
            load_expected(db,buyer_id,attempt_id,config=config)
            return {'state':'bound'}
        if row.state!='received':return {'state':row.state}
        if row.read_attempts>=config.PAYLUK_VERIFICATION_MAX_ATTEMPTS:
            row.state='review';return {'state':'review'}
        _,_,terms,_,command=current(db,buyer_id,attempt_id,config,row.max_delivery_days)
        if command!=row.command_digest:raise CaptureNeedsReview()
        saved=json.loads(open_payload(row.encrypted_response,aad(row),config))
        token=payment_token(saved.get('paymentToken'));escrow_id=identifier(saved.get('id'))
        lease,due=budget.reserve(db,config,now=now)
        if lease is None:return {'state':'deferred','not_before':due.isoformat()}
        claim=uuid4();row.state='verifying';row.read_claim=claim
        row.read_until=now+timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS);row.read_attempts+=1
    owned=adapter is None;api=adapter or StagingAPI(provider)
    record,cooldown=None,0
    try:
        try:record=await asyncio.wait_for(api.escrow(token,customer_id=terms['seller_id']),config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS)
        except PaylukAPIUnavailable as error:cooldown=error.retry_after
        except Exception:cooldown=60
        with factory.begin() as db:
            row=finish_lock(db,attempt_id)
            if row.state!='verifying' or row.read_claim!=claim:return {'state':row.state}
            row.read_claim=row.read_until=None;row.updated_at=utcnow()
            if record is None:
                row.state='received' if row.read_attempts<config.PAYLUK_VERIFICATION_MAX_ATTEMPTS else 'review'
                return {'state':row.state}
            try:
                with db.begin_nested():
                    if (not isinstance(record,CanonicalRecord) or record.data.get('id')!=escrow_id
                        or record.data.get('paymentToken')!=token):raise CaptureNeedsReview()
                    bind_attempt(db,buyer_id,attempt_id,record,config=config)
                row.state='bound'
            except (ValueError,HTTPException,SQLAlchemyError):row.state='review'
            return {'state':row.state}
    finally:
        try:budget.release(factory,config,lease,retry_after=cooldown)
        finally:
            if owned:await api.close()

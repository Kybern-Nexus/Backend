"""Default-off durable capture reads; verification never moves stock or money."""
import asyncio
import hashlib
import json
from dataclasses import asdict
from datetime import timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select

from api.infrastructure import payluk_budget as budget
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import (
    CanonicalRecord,
    PaylukAPIUnavailable,
    StagingAPI,
    identifier,
)
from api.infrastructure.payluk_capture import (
    CaptureNeedsReview,
    validate_capture,
    validate_escrow_snapshot,
)
from api.infrastructure.payluk_capture_models import (
    PaylukCaptureCheckpoint as Checkpoint,
)
from api.infrastructure.payluk_capture_models import PaylukCaptureRead as Read
from api.infrastructure.payluk_crypto import open_payload, seal
from api.infrastructure.payluk_execution_models import PaylukVerification
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukCustomerBinding, PaylukWebhookIntake
from api.infrastructure.payluk_order_bindings import (
    credential_scope,
    historical_create_digest,
    historical_expected,
    load_expected,
    locked_historical_attempt,
)
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_persistence import read_notification, staging_config
from api.infrastructure.telemetry import observed_async
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt

RUN='payluk.capture'
DISCOVER='payluk.capture.discover'
TERMINAL={'verified','review'}


def enabled(config):
    return bool(config.PAYLUK_STAGING_CAPTURE_ENABLED and config.PAYLUK_STAGING_RECONCILIATION_ENABLED)


def configure(config):
    if not enabled(config):raise CaptureNeedsReview()
    return staging_config(config,'PAYLUK_STAGING_RECONCILIATION_ENABLED')


def wake(db,row,due):
    if row.recovery_id:jobs.cancel_deadline(db,row.recovery_id)
    deadline=jobs.schedule(db,RUN,{'attempt_id':row.attempt_id},due)
    db.flush();row.recovery_id=deadline.id


def review(db,row,reason,now):
    row.state,row.reason,row.updated_at='review',reason,now
    row.claim_id=row.lease_until=None
    if row.recovery_id:jobs.cancel_deadline(db,row.recovery_id)


def new_row(binding,now):
    return Checkpoint(attempt_id=binding.attempt_id,context_digest=binding.context_digest,credential_scope=binding.credential_scope,
        generation=uuid4(),state='pending',phase='escrow',attempts=0,next_at=now,created_at=now,updated_at=now)


def start_capture(db,buyer_id,attempt_id,*,config,source_charge_id=None,now=None):
    configure(config);now=now or utcnow()
    historical_expected(db,buyer_id,attempt_id,config=config)
    binding=db.get(PaylukOrderBinding,attempt_id)
    row=db.get(Checkpoint,attempt_id,with_for_update=True)
    if source_charge_id is not None:identifier(source_charge_id)
    if row:
        if row.context_digest!=binding.context_digest or row.credential_scope!=credential_scope(config):
            review(db,row,'binding_changed',now)
        elif source_charge_id and row.source_charge_id and row.source_charge_id!=source_charge_id:
            review(db,row,'charge_conflict',now)
        elif source_charge_id and not row.source_charge_id:
            previous=scoped_snapshot(db,row,'payment',config)
            if previous and previous[0].get('id')!=source_charge_id:review(db,row,'charge_conflict',now)
            row.source_charge_id=source_charge_id
        return row
    row=new_row(binding,now);row.source_charge_id=source_charge_id;db.add(row);db.flush()
    event=jobs.enqueue(db,RUN,{'attempt_id':attempt_id},now=now);db.flush();row.delivery_event_id=event.id
    wake(db,row,now+timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS))
    return row


def read_aad(row,read):
    return f'payluk:capture-read:v1:{row.attempt_id}:{row.credential_scope}:{row.context_digest}:{read.id}:{read.generation}:{read.phase}:{read.record_digest}:{read.fetched_at.astimezone(timezone.utc).isoformat()}'


def evidence_aad(row):
    return f'payluk:capture-evidence:v1:{row.attempt_id}:{row.credential_scope}:{row.context_digest}:{row.generation}:{row.evidence_digest}:{row.verified_at.astimezone(timezone.utc).isoformat()}'


def scoped_snapshot(db,row,phase,config):
    read=db.scalar(select(Read).where(Read.attempt_id==row.attempt_id,Read.generation==row.generation,Read.phase==phase))
    if read is None:return None
    raw=open_payload(read.encrypted_record,read_aad(row,read),config)
    if hashlib.sha256(raw).hexdigest()!=read.record_digest:raise CaptureNeedsReview()
    return json.loads(raw,parse_float=Decimal),read.fetched_at


def append_read(db,row,phase,data,at,config):
    encoded=canonical(data);digest=hashlib.sha256(encoded.encode()).hexdigest()
    read=Read(id=uuid4(),attempt_id=row.attempt_id,generation=row.generation,phase=phase,record_digest=digest,fetched_at=at)
    read.encrypted_record=seal(encoded.encode(),read_aad(row,read),config);db.add(read);db.flush()


def rotate(row):
    row.generation=uuid4();row.phase='escrow';row.encrypted_evidence=row.evidence_digest=row.verified_at=None


def evidence_json(value):
    data=asdict(value);data['funded_at']=value.funded_at.isoformat()
    return canonical(data)


def lock_finish(db,attempt_id):
    stub=db.get(PaymentAttempt,attempt_id)
    db.scalar(select(CheckoutOrder).where(CheckoutOrder.id==stub.order_id).with_for_update())
    db.scalar(select(PaymentAttempt).where(PaymentAttempt.id==attempt_id).with_for_update())
    return db.get(Checkpoint,attempt_id,with_for_update=True,populate_existing=True)


@observed_async('payluk.capture')
async def step_capture(factory,buyer_id,attempt_id,*,config,adapter=None,now=None,event_id=None):
    provider=configure(config);supplied=now is not None;now=now or utcnow()
    with factory.begin() as db:
        expected=historical_expected(db,buyer_id,attempt_id,config=config)
        binding=db.get(PaylukOrderBinding,attempt_id);row=db.get(Checkpoint,attempt_id,with_for_update=True)
        if row is None:raise CaptureNeedsReview()
        if row.state in TERMINAL:return {'state':row.state}
        if row.context_digest!=binding.context_digest or row.credential_scope!=credential_scope(config):
            review(db,row,'binding_changed',now);return {'state':'review'}
        if event_id is not None:
            old=db.get(OutboxEvent,row.delivery_event_id) if row.delivery_event_id else None
            if old and old.id!=event_id and old.status=='dead':
                review(db,row,'delivery_dead',now);return {'state':'review'}
            if old and old.id!=event_id and old.status in {'pending','published'}:
                wake(db,row,now+timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS));return {'state':'delivery_pending'}
            row.delivery_event_id=event_id
        if row.state=='reading' and row.lease_until>now:return {'state':'busy'}
        row.claim_id=row.lease_until=None;row.state='pending'
        if row.next_at>now:
            wake(db,row,row.next_at);return {'state':'deferred','not_before':row.next_at.isoformat()}
        if row.attempts>=config.PAYLUK_VERIFICATION_MAX_ATTEMPTS:
            review(db,row,'read_limit',now);return {'state':'review'}
        try:
            if row.phase=='payment':
                saved=scoped_snapshot(db,row,'escrow',config)
                if not saved:raise CaptureNeedsReview()
                if (now-saved[1]).total_seconds()>config.PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS:
                    rotate(row);row.reason='stale_snapshot'
        except ValueError:
            review(db,row,'snapshot_invalid',now);return {'state':'review'}
        lease,due=budget.reserve(db,config,now=now)
        if lease is None:
            row.next_at=due;wake(db,row,due);return {'state':'deferred','not_before':due.isoformat()}
        claim=uuid4();phase=row.phase;generation=row.generation
        row.state='reading';row.claim_id=claim;row.lease_until=now+timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS)
        row.attempts+=1;row.updated_at=now;wake(db,row,row.lease_until)
    owned=adapter is None;api=adapter or StagingAPI(provider)
    record,cooldown=None,0
    try:
        try:
            call=api.escrow(expected.token,customer_id=expected.seller_id) if phase=='escrow' else api.transaction(expected.reference,customer_id=expected.buyer_id)
            record=await asyncio.wait_for(call,config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS)
        except PaylukAPIUnavailable as error:cooldown=error.retry_after
        except Exception:cooldown=60
        finished=now if supplied else utcnow()
        with factory.begin() as db:
            row=lock_finish(db,attempt_id)
            if row.claim_id!=claim or row.state!='reading' or row.generation!=generation:return {'state':row.state}
            row.claim_id=row.lease_until=None;row.state='pending';row.updated_at=finished
            if record is None:
                row.state='pending';row.reason='provider_unavailable';row.next_at=finished+timedelta(seconds=max(cooldown,config.PAYLUK_API_MIN_INTERVAL_SECONDS))
                if row.attempts>=config.PAYLUK_VERIFICATION_MAX_ATTEMPTS:review(db,row,'read_limit',finished)
                else:wake(db,row,row.next_at)
                return {'state':row.state}
            try:
                if not isinstance(record,CanonicalRecord) or not isinstance(record.data,dict):raise CaptureNeedsReview()
                append_read(db,row,phase,record.data,finished,config)
                current=historical_expected(db,buyer_id,attempt_id,config=config)
                binding=db.get(PaylukOrderBinding,attempt_id)
                if row.context_digest!=binding.context_digest or row.credential_scope!=credential_scope(config):raise CaptureNeedsReview()
                if phase=='escrow':
                    from api.infrastructure.payluk_escrow_models import (
                        PaylukEscrowDispatch,
                    )
                    created=db.get(PaylukEscrowDispatch,attempt_id)
                    if (not created or created.environment!=provider_environment(config) or created.merchant_id!=config.PAYLUK_MERCHANT_ID
                        or created.credential_scope!=row.credential_scope or historical_create_digest(db,buyer_id,attempt_id,config,created.max_delivery_days)!=created.command_digest
                        or type(record.data.get('maxDelivery')) is not int or record.data['maxDelivery']!=created.max_delivery_days
                        or record.data.get('deliveryTimeline')!='days'):raise CaptureNeedsReview()
                    funded=validate_escrow_snapshot(current,record.data,now=finished,allow_pending=True)
                    if funded is None:
                        if (finished-row.created_at).total_seconds() >= config.PAYLUK_CAPTURE_PENDING_WINDOW_SECONDS:
                            review(db,row,'pending_window_elapsed',finished)
                            return {'state':'review'}
                        rotate(row)
                        row.reason='awaiting_funding'
                        # Valid unpaid state is not a transport failure. Keep
                        # polling slowly within a bounded lifetime, preserving
                        # the consecutive provider-failure retry limit.
                        row.attempts=0
                    else:row.phase='payment';row.reason=None
                else:
                    saved=scoped_snapshot(db,row,'escrow',config)
                    if not saved:raise CaptureNeedsReview()
                    if (finished-saved[1]).total_seconds()>config.PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS:
                        rotate(row);row.reason='stale_snapshot'
                    else:
                        evidence=validate_capture(current,saved[0],record.data,now=finished)
                        if row.source_charge_id and row.source_charge_id!=evidence.charge_id:raise CaptureNeedsReview()
                        encoded=evidence_json(evidence);row.evidence_digest=hashlib.sha256(encoded.encode()).hexdigest();row.verified_at=finished
                        row.encrypted_evidence=seal(encoded.encode(),evidence_aad(row),config)
                        row.state='verified';row.reason=None;jobs.cancel_deadline(db,row.recovery_id)
                        from api.infrastructure.payluk_application import (
                            queue_application,
                        )
                        queue_application(db,row,config=config,now=finished)
                        return {'state':'verified'}
                delay = max(config.PAYLUK_API_MIN_INTERVAL_SECONDS, config.PAYLUK_CAPTURE_PENDING_INTERVAL_SECONDS) if row.reason == 'awaiting_funding' else config.PAYLUK_API_MIN_INTERVAL_SECONDS
                row.state='pending';row.next_at=finished+timedelta(seconds=delay);wake(db,row,row.next_at)
            except (ValueError,TypeError,KeyError,HTTPException):review(db,row,'canonical_mismatch',finished)
            return {'state':row.state}
    finally:
        try:budget.release(factory,config,lease,retry_after=cooldown,now=now if supplied else None)
        finally:
            if owned:await api.close()


def _load_capture_evidence(db,buyer_id,attempt_id,*,config,now=None,historical=False):
    configure(config)
    loader=historical_expected if historical else load_expected
    expected=loader(db,buyer_id,attempt_id,config=config)
    row=db.get(Checkpoint,attempt_id);binding=db.get(PaylukOrderBinding,attempt_id)
    if (not row or row.state!='verified' or row.context_digest!=binding.context_digest
        or row.credential_scope!=credential_scope(config)
        or ((now or utcnow())-row.verified_at).total_seconds()>config.PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS):raise CaptureNeedsReview()
    escrow=scoped_snapshot(db,row,'escrow',config);transaction=scoped_snapshot(db,row,'payment',config)
    if not escrow or not transaction:raise CaptureNeedsReview()
    value=validate_capture(expected,escrow[0],transaction[0],now=row.verified_at)
    raw=open_payload(row.encrypted_evidence,evidence_aad(row),config)
    if hashlib.sha256(raw).hexdigest()!=row.evidence_digest or raw.decode()!=evidence_json(value):raise CaptureNeedsReview()
    return value


def load_capture_evidence(db,buyer_id,attempt_id,*,config,now=None,historical=False):
    try:
        return _load_capture_evidence(db,buyer_id,attempt_id,config=config,now=now,historical=historical)
    except (ValueError,TypeError,KeyError,AttributeError):
        raise CaptureNeedsReview() from None


def discover_bound_captures(factory, config, *, limit=25, now=None):
    """Recover missing funding notifications from existing owned bindings only.

    Scheduling makes no provider calls. Existing terminal/review checkpoints are
    never rotated, and old/closed orders still use normal late-funding recovery.
    """
    if not enabled(config):
        return 0
    configure(config)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Invalid capture discovery batch size')
    scope = credential_scope(config)
    now = now or utcnow()
    with factory() as db:
        candidates = list(db.execute(select(PaylukOrderBinding.attempt_id, CheckoutOrder.buyer_id)
            .join(PaymentAttempt, PaymentAttempt.id == PaylukOrderBinding.attempt_id)
            .join(CheckoutOrder, CheckoutOrder.id == PaymentAttempt.order_id)
            .outerjoin(Checkpoint, Checkpoint.attempt_id == PaylukOrderBinding.attempt_id)
            .where(PaylukOrderBinding.environment == provider_environment(config),
                PaylukOrderBinding.merchant_id == config.PAYLUK_MERCHANT_ID,
                PaylukOrderBinding.credential_scope == scope,
                PaymentAttempt.provider == 'payluk',
                PaymentAttempt.state.in_(['created', 'pending', 'unknown', 'failed']),
                Checkpoint.attempt_id.is_(None))
            .order_by(PaylukOrderBinding.created_at, PaylukOrderBinding.attempt_id).limit(limit)))
    count = 0
    for attempt_id, owner in candidates:
        # Each candidate commits independently. Historical loading takes the
        # ordinary owner/order/attempt locks, serializing concurrent discoverers.
        with factory.begin() as db:
            try:
                with db.begin_nested():
                    start_capture(db, owner, attempt_id, config=config, now=now)
            except (ValueError, HTTPException):
                # Retain a review checkpoint rather than repeatedly selecting a
                # broken old binding and starving later candidates.
                locked_historical_attempt(db, owner, attempt_id)
                binding = db.get(PaylukOrderBinding, attempt_id)
                row = db.get(Checkpoint, attempt_id, with_for_update=True)
                if row is None:
                    row = new_row(binding, now)
                    db.add(row)
                    review(db, row, 'binding_unavailable', now)
            count += 1
    return count


def sweep_captures(factory,config,*,limit=25,now=None):
    if not enabled(config):return 0
    configure(config);scope=credential_scope(config);now=now or utcnow()
    count=discover_bound_captures(factory,config,limit=min(limit,100),now=now)
    with factory.begin() as db:
        rows=list(db.scalars(select(Checkpoint).join(PaylukOrderBinding).where(
            PaylukOrderBinding.environment==provider_environment(config),PaylukOrderBinding.merchant_id==config.PAYLUK_MERCHANT_ID,
            Checkpoint.credential_scope==scope,Checkpoint.state.in_(['pending','reading'])
        ).order_by(Checkpoint.next_at).limit(limit).with_for_update(of=Checkpoint,skip_locked=True)))
        for row in rows:
            if row.state=='reading' and row.lease_until>now:continue
            old=db.get(OutboxEvent,row.delivery_event_id) if row.delivery_event_id else None
            if old and old.status=='dead':review(db,row,'delivery_dead',now);continue
            if old and old.status in {'pending','published'}:continue
            deadline=db.get(PersistedDeadline,row.recovery_id) if row.recovery_id else None
            if deadline and deadline.status=='pending':continue
            emitted=db.get(OutboxEvent,deadline.event_id) if deadline else None
            if emitted and emitted.status=='dead':review(db,row,'delivery_dead',now);continue
            if emitted and emitted.status in {'pending','published'}:continue
            row.claim_id=row.lease_until=None;row.state='pending'
            wake(db,row,max(now,row.next_at));count+=1
    return count


def accept_event(db,event):
    if event.event_type!=DISCOVER:return
    from api.v1.utils.config import settings
    discover(db,UUID(event.refs['intake_id']),config=settings)


def discover(db,intake_id,*,config):
    if not enabled(config):return
    configure(config)
    intake=db.get(PaylukWebhookIntake,intake_id)
    verification=db.scalar(select(PaylukVerification).where(PaylukVerification.intake_id==intake_id))
    if (not intake or intake.event!='payment.escrow.success' or intake.state!='verified' or not verification or verification.state!='verified'
        or intake.environment!=provider_environment(config) or intake.merchant_id!=config.PAYLUK_MERCHANT_ID):return
    aad=f'payluk:canonical:v1:{verification.id}:{intake.id}:{verification.canonical_digest}'
    raw=open_payload(verification.encrypted_canonical,aad,config)
    if hashlib.sha256(raw).hexdigest()!=verification.canonical_digest:raise CaptureNeedsReview()
    data=json.loads(raw,parse_float=Decimal);received=json.loads(read_notification(intake,config),parse_float=Decimal)['data']
    candidate=db.scalar(select(PaymentAttempt).join(PaylukOrderBinding).where(PaymentAttempt.provider=='payluk',
        PaymentAttempt.reference==data.get('reference'),PaylukOrderBinding.environment==provider_environment(config),PaylukOrderBinding.merchant_id==config.PAYLUK_MERCHANT_ID))
    if not candidate:return
    binding=db.get(PaylukOrderBinding,candidate.id);buyer_binding=db.get(PaylukCustomerBinding,binding.buyer_binding_id)
    owner=db.get(CheckoutOrder,candidate.order_id).buyer_id
    try:
        if received.get('customerId')!=buyer_binding.customer_id:raise CaptureNeedsReview()
        start_capture(db,owner,candidate.id,config=config,source_charge_id=identifier(data.get('id')))
    except (ValueError,HTTPException):
        # A known order's paid notification must not disappear when its profile
        # became unavailable. Retain an operator-review checkpoint, without I/O.
        db.scalar(select(CheckoutOrder).where(CheckoutOrder.id==candidate.order_id).with_for_update())
        row=db.get(Checkpoint,candidate.id,with_for_update=True)
        if not row:row=new_row(binding,utcnow());db.add(row)
        review(db,row,'source_binding_unavailable',utcnow())


async def process_event(factory,event_id,*,config=None,adapter=None,now=None):
    if config is None:
        from api.v1.utils.config import settings
        config=settings
    if not enabled(config):return 'disabled'
    with factory() as db:
        event=db.get(OutboxEvent,UUID(str(event_id)))
        if not event or event.event_type!=RUN or event.status!='completed':return 'irrelevant'
        attempt_id=UUID(event.refs['attempt_id']);row=db.get(Checkpoint,attempt_id);binding=db.get(PaylukOrderBinding,attempt_id)
        if not row or not binding or binding.merchant_id!=config.PAYLUK_MERCHANT_ID:return 'unavailable'
        attempt=db.get(PaymentAttempt,attempt_id);owner=db.get(CheckoutOrder,attempt.order_id).buyer_id
    try:
        return (await step_capture(factory,owner,attempt_id,config=config,adapter=adapter,now=now,event_id=event.id))['state']
    except (CaptureNeedsReview,HTTPException):
        # Worker identity comes from the stored order, not a browser command.
        # A queued read whose owner/profile became unavailable needs review,
        # not repeated post-consumption infrastructure failures.
        with factory.begin() as db:
            row=lock_finish(db,attempt_id)
            if row.state not in TERMINAL:review(db,row,'binding_unavailable',now or utcnow())
            return row.state

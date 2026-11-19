"""Durable read-only seller escrow monitoring after verified funding."""
import asyncio
import hashlib
import json
from datetime import timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from api.infrastructure import payluk_budget as budget
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import (
    CanonicalRecord,
    PaylukAPIUnavailable,
    StagingAPI,
)
from api.infrastructure.payluk_capture import validate_capture, validate_escrow_snapshot
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint
from api.infrastructure.payluk_crypto import open_payload, seal
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_order_bindings import (
    credential_scope,
    historical_expected,
    locked_historical_attempt,
)
from api.infrastructure.payluk_order_models import PaylukOrderBinding as Binding
from api.infrastructure.payluk_persistence import staging_config
from api.infrastructure.payluk_settlement_poll_models import (
    PaylukSettlementPoll as Poll,
)
from api.infrastructure.telemetry import observed_async
from api.modules.commerce import finance_cases, ledger
from api.modules.commerce.orchestration_models import FinanceCaseEvent
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt

EVENT = 'payluk.settlement.poll'


def enabled(config):
    return bool(config.PAYLUK_STAGING_SETTLEMENT_POLL_ENABLED and config.PAYLUK_STAGING_CAPTURE_ENABLED
        and config.PAYLUK_STAGING_RECONCILIATION_ENABLED)


def aad(row):
    base = f'payluk:settlement:v1:{row.attempt_id}:{row.credential_scope}:{row.context_digest}:{row.record_digest}:{row.observed_at.astimezone(timezone.utc).isoformat()}'
    return base + (':payment' if row.record_phase == 'payment' else '')


def hold(db, row, reason, now):
    row.state, row.reason = 'review', reason
    case = finance_cases.open_case(db, 'settlement', row.attempt_id, reason, financial_hold=True, now=now)
    client_id = uuid5(case.id, 'poll:' + str(row.attempt_id))
    if not db.scalar(select(FinanceCaseEvent.id).where(FinanceCaseEvent.case_id == case.id, FinanceCaseEvent.client_id == client_id)):
        db.add(FinanceCaseEvent(case_id=case.id, client_id=client_id, actor_id=None, action='provider_observed',
            reason_code=reason, fingerprint=ledger.digest([str(row.attempt_id), reason, row.record_digest]),
            evidence_id=row.attempt_id, evidence_kind='payluk_poll', occurred_at=now))
        case.revision += 1


def sweep(db, config, *, limit=25, now=None):
    if not enabled(config): return 0
    if type(limit) is not int or not 1 <= limit <= 100: raise ValueError('Invalid poll batch size')
    now = now or utcnow()
    scope = credential_scope(config)
    candidates = db.scalars(select(Binding).join(PaylukCaptureCheckpoint,
        PaylukCaptureCheckpoint.attempt_id == Binding.attempt_id).outerjoin(Poll, Poll.attempt_id == Binding.attempt_id)
        .where(Binding.environment == provider_environment(config), Binding.merchant_id == config.PAYLUK_MERCHANT_ID,
            Binding.credential_scope == scope, PaylukCaptureCheckpoint.state == 'verified', Poll.attempt_id.is_(None))
        .order_by(Binding.created_at, Binding.attempt_id).limit(limit))
    for binding in candidates:
        db.execute(insert(Poll).values(attempt_id=binding.attempt_id, credential_scope=scope,
            context_digest=binding.context_digest, state='ready', attempts=0, phase='escrow', record_phase='escrow', next_at=now, created_at=now)
            .on_conflict_do_nothing())
    rows = db.scalars(select(Poll).join(Binding).where(Binding.environment == provider_environment(config),
        Binding.merchant_id == config.PAYLUK_MERCHANT_ID, Poll.credential_scope == scope,
        Poll.state.in_(['ready', 'reading']), Poll.next_at <= now)
        .order_by(Poll.next_at, Poll.attempt_id).limit(limit).with_for_update(of=Poll, skip_locked=True))
    count = 0
    for row in rows:
        if row.lease_until and row.lease_until > now: continue
        old = db.get(OutboxEvent, row.event_id) if row.event_id else None
        if old and old.status in {'pending', 'published'}: continue
        if old and old.status == 'dead':
            hold(db, row, 'settlement_delivery_dead', now)
            continue
        event = jobs.enqueue(db, EVENT, {'attempt_id': row.attempt_id}, now=now)
        db.flush()
        row.event_id = event.id
        row.state, row.claim_id, row.lease_until = 'reading', None, None
        row.next_at = now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS)
        count += 1
    return count


def accept_event(db, event):
    return None


@observed_async('payluk.settlement.poll')
async def process_event(factory, event_id, *, config=None, adapter=None, now=None):
    if config is None:
        from api.v1.utils.config import settings
        config = settings
    if not enabled(config): return 'disabled'
    supplied = now is not None
    now = now or utcnow()
    with factory.begin() as db:
        event = db.get(OutboxEvent, UUID(str(event_id)))
        if not event or event.event_type != EVENT or event.status != 'completed': return 'irrelevant'
        ident = UUID(event.refs['attempt_id'])
        stub = db.get(PaymentAttempt, ident)
        if not stub: return 'missing'
        owner = db.get(CheckoutOrder, stub.order_id).buyer_id
        locked_historical_attempt(db, owner, ident)
        row = db.get(Poll, ident, with_for_update=True)
        if not row or row.event_id != event.id or row.state == 'review': return 'stale'
        if row.state == 'reading' and row.lease_until and row.lease_until > now: return 'busy'
        # An already-completed delivery must not repeat a successful read.
        if row.state == 'ready' and row.observed_at and row.next_at > now: return 'deferred'
        if (now-row.created_at).total_seconds() >= config.PAYLUK_SETTLEMENT_POLL_WINDOW_SECONDS:
            hold(db, row, 'settlement_window_elapsed', now)
            return 'review'
        try:
            expected = historical_expected(db, owner, ident, config=config)
            if row.credential_scope != credential_scope(config) or row.context_digest != db.get(Binding, ident).context_digest:
                raise ValueError()
        except (ValueError, HTTPException):
            hold(db, row, 'settlement_binding_changed', now)
            return 'review'
        if row.phase == 'payment' and (not row.escrow_observed_at or
            (now-row.escrow_observed_at).total_seconds() > config.PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS):
            row.phase, row.reason = 'escrow', 'stale_settlement_pair'
        phase = row.phase
        lease, due = budget.reserve(db, config, now=now)
        if lease is None:
            row.state, row.next_at = 'ready', due
            return 'deferred'
        claim = uuid4()
        row.state, row.claim_id = 'reading', claim
        row.lease_until = now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS)
        row.next_at = row.lease_until
        row.attempts += 1
    owned = adapter is None
    api = adapter or StagingAPI(staging_config(config, 'PAYLUK_STAGING_RECONCILIATION_ENABLED'))
    record, cooldown = None, 0
    try:
        try:
            call = api.escrow(expected.token, customer_id=expected.seller_id) if phase == 'escrow' else api.transaction(expected.reference, customer_id=expected.buyer_id)
            record = await asyncio.wait_for(call, config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS)
        except PaylukAPIUnavailable as exc: cooldown = exc.retry_after
        except Exception: cooldown = 60
        finished = now if supplied else utcnow()
        with factory.begin() as db:
            locked_historical_attempt(db, owner, ident)
            row = db.get(Poll, ident, with_for_update=True)
            if row.claim_id != claim or row.event_id != event.id: return 'stale'
            row.claim_id = row.lease_until = None
            if record is None:
                row.state, row.reason = 'ready', 'provider_unavailable'
                row.next_at = finished + timedelta(seconds=max(cooldown, config.PAYLUK_API_MIN_INTERVAL_SECONDS))
                if row.attempts >= config.PAYLUK_VERIFICATION_MAX_ATTEMPTS: hold(db, row, 'settlement_read_limit', finished)
                return row.state
            try:
                current = historical_expected(db, owner, ident, config=config)
                if current != expected or row.context_digest != db.get(Binding, ident).context_digest:
                    raise ValueError()
                if not isinstance(record, CanonicalRecord) or not isinstance(record.data, dict): raise ValueError()
                raw = canonical(record.data).encode()
                row.record_digest, row.observed_at, row.record_phase = hashlib.sha256(raw).hexdigest(), finished, phase
                row.encrypted_record = seal(raw, aad(row), config)
                if phase == 'escrow':
                    validate_escrow_snapshot(expected, record.data, now=finished)
                    if record.data.get('status') != 'ONGOING': raise ValueError()
                    row.escrow_record, row.escrow_digest, row.escrow_observed_at = row.encrypted_record, row.record_digest, finished
                    row.phase = 'payment'
                else:
                    # Authenticate the paired seller read and compare the buyer
                    # read to the original verified funding charge, not merely
                    # a matching payment reference or escrow status.
                    snapshot = SimpleNamespace(attempt_id=row.attempt_id, credential_scope=row.credential_scope,
                        context_digest=row.context_digest, record_digest=row.escrow_digest,
                        observed_at=row.escrow_observed_at, record_phase='escrow')
                    saved = open_payload(row.escrow_record, aad(snapshot), config)
                    if hashlib.sha256(saved).hexdigest() != row.escrow_digest: raise ValueError()
                    escrow = json.loads(saved, parse_float=Decimal)
                    evidence = validate_capture(expected, escrow, record.data, now=finished)
                    from api.infrastructure.payluk_capture_workflow import (
                        scoped_snapshot,
                    )
                    checkpoint = db.get(PaylukCaptureCheckpoint, ident)
                    if (not checkpoint or checkpoint.state != 'verified'
                        or checkpoint.context_digest != row.context_digest
                        or checkpoint.credential_scope != row.credential_scope): raise ValueError()
                    original = scoped_snapshot(db, checkpoint, 'payment', config)
                    if not original or evidence.charge_id != original[0].get('id'): raise ValueError()
                    if (finished-row.escrow_observed_at).total_seconds() > config.PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS:
                        # Retain the read but repeat a fresh pair. Never infer
                        # finality from an expired or incomplete pair.
                        row.phase, row.state, row.reason = 'escrow', 'ready', 'stale_settlement_pair'
                        row.attempts = 0
                        row.next_at = finished + timedelta(seconds=config.PAYLUK_API_MIN_INTERVAL_SECONDS)
                        return 'ready'
                    row.phase = 'escrow'

            except (ValueError, HTTPException):
                hold(db, row, 'provider_settlement_review', finished)
                return 'review'
            row.state, row.reason, row.attempts = 'ready', None, 0
            row.next_at = finished + timedelta(seconds=config.PAYLUK_API_MIN_INTERVAL_SECONDS if row.phase == 'payment' else config.PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS)
            return 'ready'
    finally:
        try: budget.release(factory, config, lease, retry_after=cooldown, now=now if supplied else None)
        finally:
            if owned: await api.close()

"""Internal staging-only bridge. No HTTP entry point or provider money movement.

Caller owns the transaction. Receipt, stock, ledger and shipment writes are
atomic through the commerce coordinator; infrastructure errors must propagate.
Worker application uses the same transaction; unavailable-profile recovery
requires operator review.
"""
from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint
from api.infrastructure.payluk_capture_workflow import configure, load_capture_evidence, scoped_snapshot
from api.infrastructure.payluk_order_bindings import locked_attempt
from api.modules.commerce import payments


def apply_capture(db, buyer_id, attempt_id, *, config, now=None):
    """Apply fresh, held test funding to its already bound commercial attempt.

    Replays use the coordinator's deterministic receipt key. This conservative
    boundary requires current owner eligibility, even for a previous receipt;
    changed profiles or expired evidence require operator recovery, not bypass.
    """
    if not config.PAYLUK_STAGING_APPLY_ENABLED:
        raise CaptureNeedsReview()
    configure(config)
    now = now or utcnow()
    # Preserve commerce lock order: owner, order, attempt, then checkpoint.
    locked_attempt(db, buyer_id, attempt_id)
    checkpoint = db.scalar(select(PaylukCaptureCheckpoint).where(
        PaylukCaptureCheckpoint.attempt_id == attempt_id
    ).with_for_update().execution_options(populate_existing=True))
    if not checkpoint or not checkpoint.verified_at or checkpoint.verified_at > now:
        raise CaptureNeedsReview()
    evidence = load_capture_evidence(db, buyer_id, attempt_id, config=config, now=now)
    escrow, fetched_at = scoped_snapshot(db, checkpoint, 'escrow', config)
    if (escrow.get('state') != 'OPENED' or escrow.get('status') != 'ONGOING'
        or fetched_at > now
        or (now - fetched_at).total_seconds() > config.PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS):
        raise CaptureNeedsReview()
    observation = payments.TrustedObservation(
        provider='payluk', reference=evidence.reference,
        event_id='payluk:capture:' + evidence.charge_id,
        charge_id=evidence.charge_id, outcome='captured',
        amount_minor=evidence.amount_minor, currency=evidence.currency,
        funded_at=evidence.funded_at,
    )
    # Savepoint also protects callers that catch a downstream ledger exception.
    with db.begin_nested():
        return payments.observe(db, observation, now=now)


EVENT = 'payluk.capture.apply'


def queue_application(db, checkpoint, *, config, now=None):
    """Commit an ID-only delivery command with the verified checkpoint."""
    if not config.PAYLUK_STAGING_APPLY_ENABLED:
        return None
    configure(config)
    from api.infrastructure.payluk_capture_models import PaylukCaptureApplication as Application
    from api.infrastructure.jobs import service as jobs
    if checkpoint.state != 'verified' or not checkpoint.evidence_digest:
        raise CaptureNeedsReview()
    existing = db.get(Application, checkpoint.attempt_id)
    if existing:
        return existing
    now = now or utcnow()
    event = jobs.enqueue(db, EVENT, {'attempt_id': checkpoint.attempt_id}, now=now)
    db.flush()
    row = Application(attempt_id=checkpoint.attempt_id, generation=checkpoint.generation,
        evidence_digest=checkpoint.evidence_digest, credential_scope=checkpoint.credential_scope,
        state='queued', event_id=event.id, created_at=now, updated_at=now)
    db.add(row)
    db.flush()
    return row


def accept_event(db, event, *, config=None, now=None):
    """Inbox receipt, decision and commerce effects share the consume transaction."""
    from uuid import UUID
    from fastapi import HTTPException
    from api.infrastructure.payluk_capture_models import PaylukCaptureApplication as Application
    from api.modules.commerce.payment_models import PaymentAttempt
    from api.modules.commerce.order_models import CheckoutOrder
    if config is None:
        from api.v1.utils.config import settings
        config = settings
    if event.event_type != EVENT:
        return
    # Raising preserves retryability if a command arrives at a disabled worker.
    if not config.PAYLUK_STAGING_APPLY_ENABLED:
        raise CaptureNeedsReview()
    configure(config)
    attempt_id = UUID(event.refs['attempt_id'])
    stub = db.get(PaymentAttempt, attempt_id)
    if not stub:
        raise CaptureNeedsReview()
    owner = db.get(CheckoutOrder, stub.order_id).buyer_id
    now = now or utcnow()
    # Eligibility failures become retained review decisions; database failures
    # propagate so the entire inbox/commerce/audit transaction is retried.
    try:
        locked_attempt(db, owner, attempt_id)
    except HTTPException:
        row = db.get(Application, attempt_id, with_for_update=True)
        if row and row.event_id == event.id and row.state == 'queued':
            row.state, row.reason, row.updated_at = 'review', 'owner_unavailable', now
        return
    checkpoint = db.get(PaylukCaptureCheckpoint, attempt_id, with_for_update=True)
    row = db.get(Application, attempt_id, with_for_update=True)
    if not row or row.event_id != event.id:
        raise CaptureNeedsReview()
    if row.state != 'queued':
        return
    try:
        if (not checkpoint or checkpoint.generation != row.generation
            or checkpoint.evidence_digest != row.evidence_digest
            or checkpoint.credential_scope != row.credential_scope):
            raise CaptureNeedsReview()
        apply_capture(db, owner, attempt_id, config=config, now=now)
    except (CaptureNeedsReview, HTTPException):
        row.state, row.reason = 'review', 'evidence_unavailable'
    else:
        db.refresh(stub)
        row.state = 'applied' if stub.state == 'confirmed' else 'recovery'
        row.reason = None if row.state == 'applied' else 'coordinator_recovery'
    row.updated_at = now

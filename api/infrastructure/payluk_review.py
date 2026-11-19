"""Trusted maintenance-only re-verification. No HTTP or manual funding decision."""
import hashlib
import re
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_capture_models import (
    PaylukCaptureApplication as Application,
)
from api.infrastructure.payluk_capture_models import (
    PaylukCaptureCheckpoint as Checkpoint,
)
from api.infrastructure.payluk_capture_workflow import RUN, configure, rotate, wake
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_order_bindings import (
    credential_scope,
    historical_expected,
    locked_historical_attempt,
)
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_review_models import PaylukReverificationAudit as Audit
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import (
    PaymentAttempt,
    PaymentReceipt,
    PaymentRecovery,
)

REASONS = {'provider_recovered', 'stale_evidence', 'investigation_complete'}


def request_reverification(db, attempt_id, *, command_id, expected_generation, operator_ref, reason, config, now=None):
    if not config.PAYLUK_STAGING_REVIEW_ENABLED:
        raise CaptureNeedsReview()
    configure(config)
    now = now or utcnow()
    if (not all(isinstance(value, UUID) for value in [attempt_id, command_id, expected_generation])
        or not isinstance(operator_ref, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.:/-]{2,79}', operator_ref)
        or not isinstance(reason, str) or reason not in REASONS):
        raise CaptureNeedsReview()
    digest = hashlib.sha256(canonical({'attempt': str(attempt_id), 'generation': str(expected_generation),
        'operator': operator_ref, 'reason': reason}).encode()).hexdigest()
    stub = db.get(PaymentAttempt, attempt_id)
    if not stub:
        raise CaptureNeedsReview()
    owner = db.get(CheckoutOrder, stub.order_id).buyer_id
    attempt, order = locked_historical_attempt(db, owner, attempt_id)
    checkpoint = db.get(Checkpoint, attempt_id, with_for_update=True, populate_existing=True)
    binding = db.get(PaylukOrderBinding, attempt_id)
    if not binding or binding.environment != provider_environment(config) or binding.merchant_id != config.PAYLUK_MERCHANT_ID:
        raise CaptureNeedsReview()
    previous = db.get(Audit, command_id)
    if previous:
        if previous.command_digest != digest or previous.credential_scope != credential_scope(config):
            raise CaptureNeedsReview()
        return previous
    expected = historical_expected(db, owner, attempt_id, config=config)
    from api.infrastructure.payluk_settlement_guard import ensure_no_adverse_settlement
    ensure_no_adverse_settlement(db, expected, config=config)
    binding = db.get(PaylukOrderBinding, attempt_id)
    app = db.get(Application, attempt_id, with_for_update=True, populate_existing=True)
    captured = db.scalar(select(PaymentReceipt.id).where(PaymentReceipt.attempt_id == attempt_id,
        PaymentReceipt.outcome.in_(['captured', 'refunded'])).limit(1))
    recovery = db.scalar(select(PaymentRecovery.attempt_id).where(PaymentRecovery.attempt_id == attempt_id,
        PaymentRecovery.charge_id != 'system:unconfirmed').limit(1))
    count = db.scalar(select(func.count()).select_from(Audit).where(Audit.attempt_id == attempt_id))
    if (not checkpoint or checkpoint.generation != expected_generation or checkpoint.state not in {'verified', 'review'}
        or checkpoint.context_digest != binding.context_digest
        or app and (app.credential_scope != checkpoint.credential_scope
            or app.generation != checkpoint.generation and not requeue_authorized(db, checkpoint, app, config=config))
        or checkpoint.reason == 'charge_conflict' or checkpoint.credential_scope != credential_scope(config)
        or attempt.state not in {'created', 'pending', 'unknown', 'failed'}
        or order.status not in {'unpaid', 'payment_pending', 'expired', 'cancelled'}
        or captured or recovery or app and app.state != 'review'
        or count >= config.PAYLUK_REVIEW_MAX_REVERIFICATIONS):
        raise CaptureNeedsReview()
    generation = uuid4()
    row = Audit(command_id=command_id, command_digest=digest, attempt_id=attempt_id,
        operator_ref=operator_ref, reason=reason, credential_scope=checkpoint.credential_scope,
        context_digest=checkpoint.context_digest, old_generation=checkpoint.generation, new_generation=generation,
        old_state=checkpoint.state, old_reason=checkpoint.reason, old_verified_at=checkpoint.verified_at,
        old_evidence_digest=checkpoint.evidence_digest, old_encrypted_evidence=checkpoint.encrypted_evidence,
        old_delivery_event_id=checkpoint.delivery_event_id,
        old_application_generation=app.generation if app else None,
        old_application_state=app.state if app else None, old_application_reason=app.reason if app else None,
        old_application_event_id=app.event_id if app else None,
        old_application_evidence_digest=app.evidence_digest if app else None, created_at=now)
    db.add(row)
    rotate(checkpoint)
    checkpoint.generation = generation
    checkpoint.state, checkpoint.reason, checkpoint.attempts = 'pending', None, 0
    checkpoint.claim_id = checkpoint.lease_until = None
    checkpoint.next_at = checkpoint.updated_at = now
    event = jobs.enqueue(db, RUN, {'attempt_id': attempt_id}, now=now)
    db.flush()
    checkpoint.delivery_event_id = event.id
    wake(db, checkpoint, now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS))
    return row


def requeue_authorized(db, checkpoint, app, *, config):
    """A prior review may be superseded only by a retained maintenance request."""
    if app.state != 'review':
        return False
    audit = db.scalar(select(Audit).where(Audit.attempt_id == checkpoint.attempt_id, Audit.new_generation == checkpoint.generation))
    return bool(audit and audit.old_application_state == 'review'
        and audit.old_application_generation == app.generation and audit.old_application_event_id == app.event_id
        and audit.old_application_reason == app.reason
        and audit.old_application_evidence_digest == app.evidence_digest
        and audit.credential_scope == app.credential_scope == checkpoint.credential_scope == credential_scope(config)
        and audit.context_digest == checkpoint.context_digest)

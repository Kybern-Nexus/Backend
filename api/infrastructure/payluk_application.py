"""Internal staging-only bridge. No HTTP entry point or provider money movement.

Caller owns the transaction. Receipt, stock, ledger and shipment writes are
atomic through the commerce coordinator; infrastructure errors must propagate.
Worker scheduling and unavailable-profile recovery remain separate work.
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

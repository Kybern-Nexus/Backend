"""Bounded local application of verified commission updates; no provider writes."""

import hashlib
from uuid import uuid4

from sqlalchemy import exists, select, true
from sqlalchemy.orm import aliased

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import CanonicalRecord
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_commission_models import (
    PaylukCommissionObservation as Observation,
)
from api.infrastructure.payluk_commissions import aad, apply_record, configure
from api.infrastructure.payluk_crypto import seal
from api.infrastructure.payluk_execution_models import (
    PaylukVerification as Verification,
)
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukWebhookIntake as Intake
from api.infrastructure.payluk_order_bindings import (
    credential_scope,
    locked_historical_attempt,
)
from api.infrastructure.payluk_settlement_guard import canonical_record
from api.modules.commerce import finance_cases
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt

EVENTS = {
    "payment.commission.success",
    "payment.commission.failed",
    "payment.commission.reversed",
}


def verified(config):
    return (
        select(Intake, Verification)
        .join(Verification, Verification.intake_id == Intake.id)
        .where(
            Intake.environment == provider_environment(config),
            Intake.merchant_id == config.PAYLUK_MERCHANT_ID,
            Intake.event.in_(EVENTS),
            Intake.state == "verified",
            Verification.state == "verified",
        )
    )


def history_requires_review(db, config, provider_id):
    """A fresh success cannot erase known verified adverse resource history."""
    base = verified(config)
    if db.scalar(
        select(Verification.id)
        .join(Intake, Intake.id == Verification.intake_id)
        .where(
            Intake.environment == provider_environment(config),
            Intake.merchant_id == config.PAYLUK_MERCHANT_ID,
            Intake.event.in_(EVENTS),
            Verification.canonical_resource_id == provider_id,
            (Intake.state == "review") | (Verification.state == "review"),
        )
        .limit(1)
    ):
        return True
    if db.execute(
        base.where(Verification.canonical_resource_id.is_(None)).limit(1)
    ).first():
        # Wait for authenticated projection backfill, without minting a permanent
        # order hold from unrelated historical commission records.
        raise CaptureNeedsReview()
    rows = db.execute(
        base.where(Verification.canonical_resource_id == provider_id)
        .order_by(Verification.updated_at, Verification.id)
        .limit(101)
    ).all()
    if len(rows) > 100:
        return True
    for intake, verification in rows:
        try:
            data = canonical_record(intake, verification, config)
            if data.get("id") != provider_id or data.get("status") != "success":
                return True
            if intake.event != "payment.commission.success":
                return True
        except (ValueError, TypeError, KeyError):
            return True
    return False


def retain_review(db, attempt_id, provider_id, digest, proof, config, now):
    """Preserve an unavailable/mismatched update without creating collection."""
    attempt = db.get(PaymentAttempt, attempt_id)
    order = db.get(CheckoutOrder, attempt.order_id)
    locked_historical_attempt(db, order.buyer_id, attempt_id)
    old = db.scalar(
        select(Observation.id).where(
            Observation.merchant_id == config.PAYLUK_MERCHANT_ID,
            Observation.provider_id == provider_id,
            Observation.canonical_digest == digest,
        )
    )
    if old:
        return
    reason = "commission_update_requires_review"
    from api.modules.commerce import rebates
    rebates.flag(db, provider_id, credential_scope(config), reason)
    finance_cases.open_case(
        db, "settlement", attempt_id, reason, financial_hold=True, now=now
    )
    row = Observation(
        id=uuid4(),
        attempt_id=attempt_id,
        collection_id=None,
        merchant_id=config.PAYLUK_MERCHANT_ID,
        provider_id=provider_id,
        credential_scope=credential_scope(config),
        canonical_digest=digest,
        state="review",
        reason=reason,
        observed_at=now,
    )
    row.encrypted_record = seal(canonical(proof).encode(), aad(row), config)
    db.add(row)
    db.flush()


def sync(db, *, config, limit=25, now=None, verification_id=None):
    """Only already-bound resource IDs can enter commercial accounting.

    The caller commits this local work. Original buyer/order/attempt locks and
    immutable observation uniqueness fence concurrent sweeps; no external I/O.
    """
    if (
        not config.PAYLUK_STAGING_RECONCILIATION_ENABLED
        or not config.PAYLUK_STAGING_APPLY_ENABLED
    ):
        return 0
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Use a bounded commission update batch")
    configure(config)
    now = now or utcnow()
    # Historical unprojected records are backfilled by the reconciliation sweep.
    if db.execute(
        verified(config).where(Verification.canonical_resource_id.is_(None)).limit(1)
    ).first():
        return 0
    known = (
        select(Observation.attempt_id, Observation.provider_id)
        .where(
            Observation.merchant_id == config.PAYLUK_MERCHANT_ID,
            Observation.credential_scope == credential_scope(config),
            Observation.provider_id == Verification.canonical_resource_id,
        )
        .order_by(Observation.observed_at, Observation.id)
        .limit(1)
        .correlate(Verification)
        .lateral()
    )
    done = aliased(Observation)
    seen = exists(
        select(done.id).where(
            done.merchant_id == config.PAYLUK_MERCHANT_ID,
            done.provider_id == Verification.canonical_resource_id,
            done.canonical_digest == Verification.canonical_digest,
        )
    )
    query = verified(config)
    if verification_id is not None:
        query = query.where(Verification.id == verification_id)
    rows = db.execute(
        query.add_columns(
            known.c.attempt_id, known.c.provider_id, CheckoutOrder.reference
        )
        .join_from(Verification, known, true())
        .join(PaymentAttempt, PaymentAttempt.id == known.c.attempt_id)
        .join(CheckoutOrder, CheckoutOrder.id == PaymentAttempt.order_id)
        .where(~seen)
        .order_by(
            CheckoutOrder.buyer_id,
            CheckoutOrder.id,
            Verification.updated_at,
            Verification.id,
        )
        .limit(limit)
    ).all()
    for intake, verification, attempt_id, provider_id, reference in rows:
        digest = verification.canonical_digest
        if not isinstance(digest, str) or len(digest) != 64:
            # Corrupt verified metadata cannot produce a financial receipt or
            # occupy every subsequent sweep. Preserve a descriptor for review.
            digest = hashlib.sha256(
                f"missing-commission-proof:{verification.id}".encode()
            ).hexdigest()
            verification.state, verification.reason = (
                "review",
                "commission_proof_unavailable",
            )
            verification.updated_at = now
            intake.state = "review"
            retain_review(
                db,
                attempt_id,
                provider_id,
                digest,
                {
                    "kind": "unavailable_commission_update",
                    "verification_id": str(verification.id),
                },
                config,
                now,
            )
            continue
        try:
            with db.begin_nested():
                data = canonical_record(intake, verification, config)
                # A corrupted projection cannot adopt another provider resource.
                if data.get("id") != provider_id:
                    raise CaptureNeedsReview()
                raw_digest = hashlib.sha256(canonical(data).encode()).hexdigest()
                if raw_digest != verification.canonical_digest:
                    raise CaptureNeedsReview()
                apply_record(
                    db,
                    reference,
                    data.get("reference"),
                    CanonicalRecord(data),
                    config,
                    now,
                )
        except (ValueError, TypeError, KeyError):
            proof = {
                "kind": "unavailable_commission_update",
                "verification_id": str(verification.id),
                "canonical_digest": verification.canonical_digest,
                "encrypted_canonical": verification.encrypted_canonical,
            }
            retain_review(
                db,
                attempt_id,
                provider_id,
                verification.canonical_digest,
                proof,
                config,
                now,
            )
    return len(rows)


EVENT = "payluk.commission.update"


def accept_event(db, event, *, config=None, now=None):
    """Outbox/inbox acknowledgement and local effects commit together."""
    from uuid import UUID

    if event.event_type != EVENT:
        return
    if config is None:
        from api.v1.utils.config import settings

        config = settings
    configure(config)
    if db.execute(
        verified(config).where(Verification.canonical_resource_id.is_(None)).limit(1)
    ).first():
        raise CaptureNeedsReview()
    sync(
        db,
        config=config,
        limit=1,
        now=now,
        verification_id=UUID(event.refs["verification_id"]),
    )

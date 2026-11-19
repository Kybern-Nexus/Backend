"""Known, unprocessed commission evidence fences financial decisions without keys."""

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import aliased

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_commission_models import (
    PaylukCommissionObservation as Observation,
)
from api.infrastructure.payluk_commission_models import (
    PaylukCommissionPoll as Poll,
)
from api.infrastructure.payluk_execution_models import (
    PaylukVerification as Verification,
)
from api.infrastructure.payluk_models import PaylukWebhookIntake as Intake
from api.infrastructure.payluk_order_models import PaylukOrderBinding

from .order_models import CheckoutOrder
from .payment_models import PaymentAttempt


def pending(db, *, store_id=None, attempt_id=None, now=None):
    """Safety reads survive disabled adapters and changed credential configuration."""
    if store_id is None and attempt_id is None:
        raise ValueError("Scope the commission safety read")
    now = now or utcnow()
    polling = (
        select(Poll.id)
        .join(PaymentAttempt, PaymentAttempt.id == Poll.attempt_id)
        .join(CheckoutOrder, CheckoutOrder.id == PaymentAttempt.order_id)
        .where(
            or_(
                Poll.state == "review",
                Poll.fresh_until <= now,
                Poll.monitor_until <= now,
                Poll.checked_at.is_not(None)
                & or_(
                    Poll.record_digest.is_(None),
                    Poll.observed_at.is_(None),
                    Poll.encrypted_record.is_(None),
                ),
            )
        )
    )
    if store_id is not None:
        polling = polling.where(CheckoutOrder.store_id == store_id)
    if attempt_id is not None:
        polling = polling.where(Poll.attempt_id == attempt_id)
    if db.scalar(polling.limit(1)) is not None:
        return True
    known = aliased(Observation)
    processed = aliased(Observation)
    seen = exists(
        select(processed.id).where(
            processed.merchant_id == Intake.merchant_id,
            processed.provider_id == Verification.canonical_resource_id,
            processed.canonical_digest == Verification.canonical_digest,
        )
    ).correlate(Intake, Verification)
    query = (
        select(Verification.id)
        .select_from(Intake)
        .join(Verification, Verification.intake_id == Intake.id)
        .join(
            known,
            (known.merchant_id == Intake.merchant_id)
            & or_(
                known.provider_id == Verification.canonical_resource_id,
                Verification.canonical_resource_id.is_(None),
            ),
        )
        .join(PaymentAttempt, PaymentAttempt.id == known.attempt_id)
        .join(CheckoutOrder, CheckoutOrder.id == PaymentAttempt.order_id)
        .where(
            Intake.environment == select(PaylukOrderBinding.environment).where(PaylukOrderBinding.attempt_id == known.attempt_id).correlate(known).scalar_subquery(),
            Intake.state.in_({"verified", "review"}),
            Verification.state.in_({"verified", "review"}),
            Intake.event.in_(
                {
                    "payment.commission.success",
                    "payment.commission.failed",
                    "payment.commission.reversed",
                }
            ),
            or_(Intake.state == "review", Verification.state == "review", ~seen),
        )
    )
    if store_id is not None:
        query = query.where(CheckoutOrder.store_id == store_id)
    if attempt_id is not None:
        query = query.where(PaymentAttempt.id == attempt_id)
    if store_id is None and attempt_id is None:
        raise ValueError("Scope the commission safety read")
    return db.scalar(query.limit(1)) is not None

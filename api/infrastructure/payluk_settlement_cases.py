"""Bound canonical adverse outcomes open review, never reverse accounting."""
from uuid import uuid5

from sqlalchemy import or_, select

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_execution_models import (
    PaylukVerification as Verification,
)
from api.infrastructure.payluk_models import PaylukWebhookIntake as Intake
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.payluk_order_models import PaylukOrderBinding as Binding
from api.infrastructure.payluk_settlement_guard import (
    canonical_record,
    project_settlement,
)
from api.modules.commerce import finance_cases, ledger
from api.modules.commerce.orchestration_models import FinanceCaseEvent
from api.modules.commerce.payment_models import PaymentAttempt


def sync(db, *, config, limit=25):
    """Bounded trusted reconciliation. Existing bindings are the only authority.

    Unbound provider resources do not enter this queue. Previously projected
    evidence is included, so deploying this slice does not lose older outcomes.
    """
    if not config.PAYLUK_STAGING_RECONCILIATION_ENABLED:
        return 0
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Invalid settlement case batch size')
    scope = credential_scope(config)
    recorded = select(FinanceCaseEvent.id).where(
        FinanceCaseEvent.evidence_id == Verification.id,
        FinanceCaseEvent.action == 'provider_observed',
        FinanceCaseEvent.evidence_kind == 'payluk_verification').correlate(Verification).exists()
    rows = db.execute(select(Intake, Verification, Binding).join(
        Verification, Verification.intake_id == Intake.id).join(Binding,
        or_(Binding.escrow_id == Verification.settlement_escrow_id,
            Binding.attempt_id.in_(select(PaymentAttempt.id).where(
                PaymentAttempt.reference == Verification.settlement_reference,
                PaymentAttempt.provider == 'payluk'))))
        .where(Intake.environment == provider_environment(config), Intake.merchant_id == config.PAYLUK_MERCHANT_ID,
            Intake.state == 'verified', Verification.state == 'verified',
            Verification.settlement_projection_version == 1, Verification.settlement_adverse == 1,
            Binding.environment == provider_environment(config), Binding.merchant_id == config.PAYLUK_MERCHANT_ID,
            Binding.credential_scope == scope, ~recorded)
        .order_by(Verification.created_at, Verification.id).limit(limit)).all()
    count = 0
    for intake, verification, binding in rows:
        data = canonical_record(intake, verification, config)
        # Validate the indexed metadata against its authenticated source again.
        from types import SimpleNamespace
        projected = SimpleNamespace()
        project_settlement(projected, intake.event, data)
        if any(getattr(projected, field) != getattr(verification, field) for field in (
            'settlement_projection_version', 'settlement_escrow_id', 'settlement_reference', 'settlement_adverse')):
            raise ValueError('Settlement projection requires investigation')
        reason = ('provider_split_review' if data.get('status') == 'SPLIT' else
            'provider_reversal_review' if data.get('status') == 'reversed' else 'provider_refund_review')
        case = finance_cases.open_case(db, 'settlement', binding.attempt_id, reason, financial_hold=True)
        # open_case serializes concurrent deliveries before this duplicate check.
        command_id = uuid5(case.id, 'payluk-settlement:' + str(verification.id))
        if db.scalar(select(FinanceCaseEvent.id).where(FinanceCaseEvent.case_id == case.id,
            FinanceCaseEvent.client_id == command_id)):
            continue
        db.add(FinanceCaseEvent(case_id=case.id, client_id=command_id, actor_id=None,
            action='provider_observed', reason_code=reason,
            fingerprint=ledger.digest({'verification': str(verification.id), 'digest': verification.canonical_digest}),
            evidence_id=verification.id, evidence_kind='payluk_verification', occurred_at=utcnow()))
        case.revision += 1
        db.flush()
        count += 1
    return count

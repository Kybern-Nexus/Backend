"""Read-only settlement safety fence; never evidence of a bank refund.

Retained verified intake is the review record. No flag can waive known adverse
settlement evidence. Corrupt evidence and unprojected historical verification fail closed.
"""
import hashlib
import json
from decimal import Decimal

from sqlalchemy import or_, select

from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import identifier
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_crypto import open_payload
from api.infrastructure.payluk_execution_models import PaylukVerification
from api.infrastructure.payluk_models import PaylukWebhookIntake

ADVERSE_EVENTS = ('escrow.refunded', 'escrow.split', 'payment.escrow.reversed')
REVIEW_LIMIT = 1000


def adverse_for(data, expected):
    """Match original commercial identifiers, never adopt provider ownership."""
    details = data.get('escrowDetails')
    details = details if isinstance(details, dict) else {}
    matches = (data.get('id') == expected.escrow_id
        or data.get('reference') == expected.reference
        or details.get('escrowId') == expected.escrow_id)
    return matches and (data.get('status') in {'REFUNDED', 'SPLIT', 'reversed'})


def project_settlement(verification, event, data):
    """Derive searchable safety metadata from the authenticated canonical record."""
    details = data.get('escrowDetails')
    # Older settlement-only projections can identify an adverse order by its
    # original reference without a transaction ID. Never invent that identity.
    verification.canonical_resource_id = identifier(data['id']) if data.get('id') is not None else None
    details = details if isinstance(details, dict) else {}
    escrow_id = data.get('id') if event.startswith('escrow.') else details.get('escrowId')
    reference = data.get('reference')
    if escrow_id is not None and (not isinstance(escrow_id, str) or len(escrow_id) != 24):
        raise ValueError('Invalid settlement escrow identifier')
    if reference is not None and (not isinstance(reference, str) or not 1 <= len(reference) <= 100):
        raise ValueError('Invalid settlement reference')
    verification.settlement_escrow_id = escrow_id
    verification.settlement_reference = reference
    verification.settlement_adverse = int(event in ADVERSE_EVENTS or data.get('status') in {'REFUNDED', 'SPLIT', 'reversed'})
    verification.settlement_projection_version = 1


def canonical_record(intake, verification, config):
    aad = f'payluk:canonical:v1:{verification.id}:{intake.id}:{verification.canonical_digest}'
    raw = open_payload(verification.encrypted_canonical, aad, config)
    if hashlib.sha256(raw).hexdigest() != verification.canonical_digest:
        raise ValueError('Invalid settlement evidence')
    data = json.loads(raw, parse_float=Decimal)
    if not isinstance(data, dict):
        raise ValueError('Invalid settlement evidence')
    return data


def scoped_query(config, environment):
    return select(PaylukWebhookIntake, PaylukVerification).join(
        PaylukVerification, PaylukVerification.intake_id == PaylukWebhookIntake.id
    ).where(PaylukWebhookIntake.environment == environment,
        PaylukWebhookIntake.merchant_id == config.PAYLUK_MERCHANT_ID,
        PaylukWebhookIntake.state == 'verified', PaylukVerification.state == 'verified')


def backfill_settlements(db, *, config, limit=100):
    """Caller commits a bounded batch. Failed authentication rolls it all back."""
    from api.infrastructure.payluk_persistence import staging_config
    staging_config(config, 'PAYLUK_STAGING_RECONCILIATION_ENABLED')
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError('Invalid settlement batch size')
    rows = db.execute(scoped_query(config, provider_environment(config)).where(or_(
        PaylukVerification.settlement_projection_version.is_(None),
        PaylukWebhookIntake.event.in_({'payment.commission.success', 'payment.commission.failed', 'payment.commission.reversed'})
        & PaylukVerification.canonical_resource_id.is_(None))
    ).order_by(PaylukVerification.id).limit(limit).with_for_update(of=PaylukVerification, skip_locked=True)).all()
    for intake, verification in rows:
        project_settlement(verification, intake.event, canonical_record(intake, verification, config))
    return len(rows)


def ensure_no_adverse_settlement(db, expected, *, config):
    from api.infrastructure.payluk_order_models import PaylukOrderBinding as Binding
    from api.infrastructure.payluk_settlement_poll_models import (
        PaylukSettlementPoll as Poll,
    )
    if db.scalar(select(Poll.attempt_id).join(Binding).where(
        Binding.escrow_id == expected.escrow_id, Binding.environment == expected.environment,
        Binding.merchant_id == config.PAYLUK_MERCHANT_ID, Poll.state == "review").limit(1)):
        raise CaptureNeedsReview()
    base = scoped_query(config, expected.environment)
    # Never silently skip encrypted history created before this projection.
    unknown = db.execute(base.where(PaylukVerification.settlement_projection_version.is_(None)).limit(1)).first()
    if unknown:
        raise CaptureNeedsReview()
    rows = db.execute(base.where(PaylukVerification.settlement_adverse == 1, or_(
        PaylukVerification.settlement_escrow_id == expected.escrow_id,
        PaylukVerification.settlement_reference == expected.reference
    )).limit(REVIEW_LIMIT + 1)).all()
    if len(rows) > REVIEW_LIMIT:
        raise CaptureNeedsReview()
    for intake, verification in rows:
        try:
            canonical_record(intake, verification, config)
        except (ValueError, TypeError, KeyError):
            raise CaptureNeedsReview() from None
        # A matching adverse projection always requires review, including a
        # conflict between its event, canonical state or searchable metadata.
        raise CaptureNeedsReview()

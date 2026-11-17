"""Read-only settlement safety fence; never evidence of a bank refund.

Retained verified intake is the review record. No flag can waive known adverse
settlement evidence. Corrupt evidence and a saturated review window fail closed.
"""
import hashlib
import json
from decimal import Decimal
from sqlalchemy import select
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


def ensure_no_adverse_settlement(db, expected, *, config):
    rows = db.execute(select(PaylukWebhookIntake, PaylukVerification).join(
        PaylukVerification, PaylukVerification.intake_id == PaylukWebhookIntake.id
    ).where(PaylukWebhookIntake.environment == 'test',
        PaylukWebhookIntake.merchant_id == config.PAYLUK_MERCHANT_ID,
        PaylukWebhookIntake.state == 'verified', PaylukVerification.state == 'verified'
    ).order_by(PaylukWebhookIntake.created_at.desc(), PaylukWebhookIntake.id).limit(REVIEW_LIMIT + 1)).all()
    if len(rows) > REVIEW_LIMIT:
        raise CaptureNeedsReview()
    for intake, verification in rows:
        try:
            aad = f'payluk:canonical:v1:{verification.id}:{intake.id}:{verification.canonical_digest}'
            raw = open_payload(verification.encrypted_canonical, aad, config)
            if hashlib.sha256(raw).hexdigest() != verification.canonical_digest:
                raise ValueError()
            data = json.loads(raw, parse_float=Decimal)
            if not isinstance(data, dict):
                raise ValueError()
            # An adverse event remains a hold even if the subsequent canonical
            # read contradicts it. Only reconciliation can resolve that conflict.
            if adverse_for(data, expected) or (intake.event in ADVERSE_EVENTS and (
                data.get('id') == expected.escrow_id or data.get('reference') == expected.reference)):
                raise CaptureNeedsReview()
        except (ValueError, TypeError, KeyError):
            raise CaptureNeedsReview() from None

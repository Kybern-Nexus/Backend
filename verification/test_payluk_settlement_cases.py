"""Real assigned/MFA review over canonical settlement evidence; no money writes."""
# ruff: noqa: F401
import hashlib
import json
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from api.infrastructure.payluk_models import PaylukWebhookIntake
from api.infrastructure.payluk_execution_models import PaylukVerification
from api.infrastructure.payluk_crypto import seal
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_settlement_guard import project_settlement
from api.infrastructure.payluk_settlement_cases import sync
from api.modules.commerce.payment_models import PaymentAttempt, PaymentReceipt
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.orchestration_models import FinanceCase, FinanceCaseEvent
from api.modules.commerce.finance_cases import Decision
from api.modules.support import work as support
from api.modules.support.models import StaffWork
from api.modules.admin.models import AdminUser, AdminSession
from verification.admin_factory import mirror_admin
from api.v1.app.user.models.user_model import User
from verification.test_support_work import agent
from verification.test_payluk_application import verified
from verification.test_payluk_capture_workflow import capture, case, scenario, prepared, buyer_cart, chat, catalog, identity, work, API, step

pytestmark = pytest.mark.integration


def adverse(db, capture, status='REFUNDED'):
    cfg = capture[3]
    binding = db.get(PaylukOrderBinding, capture[1])
    attempt = db.get(PaymentAttempt, capture[1])
    event = 'payment.escrow.reversed' if status == 'reversed' else 'escrow.' + status.lower()
    data = {'id': binding.escrow_id, 'status': status} if status != 'reversed' else {
        'reference': attempt.reference, 'status': status}
    raw = json.dumps(data).encode()
    intake = PaylukWebhookIntake(id=uuid4(), merchant_id=cfg.PAYLUK_MERCHANT_ID, environment='test',
        event=event, semantic_key=uuid4().hex.ljust(64, '0'), payload_digest=hashlib.sha256(raw).hexdigest(),
        encrypted_payload='fixture-only', state='verified')
    db.add(intake)
    db.flush()
    row = PaylukVerification(id=uuid4(), intake_id=intake.id, state='verified',
        canonical_digest=hashlib.sha256(raw).hexdigest())
    row.encrypted_canonical = seal(raw, f'payluk:canonical:v1:{row.id}:{intake.id}:{row.canonical_digest}', cfg)
    project_settlement(row, event, data)
    db.add(row)
    db.flush()
    return row


@pytest.mark.parametrize('status', ['REFUNDED', 'SPLIT', 'reversed'])
def test_adverse_case_idempotent_and_no_money_authority(capture, status):
    db = capture[0][0]()
    try:
        source = adverse(db, capture, status)
        assert sync(db, config=capture[3]) == 1
        assert sync(db, config=capture[3]) == 0
        case = db.scalar(select(FinanceCase).where(FinanceCase.target_id == capture[1]))
        assert case.financial_hold and case.target_kind == 'settlement'
        assert db.scalar(select(func.count()).select_from(FinanceCaseEvent).where(
            FinanceCaseEvent.case_id == case.id, FinanceCaseEvent.evidence_id == source.id)) == 1
        assert db.get(PaymentAttempt, capture[1]).state == 'created'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == capture[1])) == 0
    finally:
        db.rollback()
        db.close()


def test_assigned_mfa_staff_review_and_self_dealing(capture, monkeypatch):
    with agent(capture[0][0], monkeypatch) as (uid, pair):
        db = capture[0][0]()
        try:
            source = adverse(db, capture)
            sync(db, config=capture[3])
            support.sync(db)
            case = db.scalar(select(FinanceCase).where(FinanceCase.target_id == capture[1]))
            row = db.scalar(select(StaffWork).where(StaffWork.finance_id == case.id))
            user, session = db.get(AdminUser, uid), db.get(AdminSession, pair.session_id)
            with pytest.raises(HTTPException) as denied:
                support.read(db, user, session, row.id)
            assert denied.value.status_code == 403
            # Explicit native staff identities retain their marketplace link.
            for participant in (capture[0][1], capture[0][2]):
                admin = mirror_admin(db, db.get(User, participant))
                assert support.conflict(db, row, admin.id)
            assert support.conflict(db, row, uuid4())
            support.assign(db, row.reference, uid, 'synthetic-operator')
            view = support.read(db, user, session, row.id)
            attempt = db.get(PaymentAttempt, capture[1])
            assert view['target_reference'] == db.get(CheckoutOrder, attempt.order_id).reference
            assert view['evidence'][0]['kind'] == 'payluk_verification'
            assert view['settlement']['bank_refund_verified'] is False
            assert view['settlement']['refund_amount_minor'] is None
            assert support.listing(db, user, session)['total'] == 1
            command = Decision(client_id=uuid4(), expected_revision=case.revision, action='record_evidence',
                evidence_id=source.id, evidence_kind='payluk_verification')
            result = support.reconcile(db, user, session, row.id, command)
            assert result['financial_hold'] and result['money_moved'] is False
            assert support.reconcile(db, user, session, row.id, command) == result
            assert attempt.state == 'created'
            with pytest.raises(HTTPException) as wrong:
                support.reconcile(db, user, session, row.id, Decision(client_id=uuid4(),
                    expected_revision=case.revision, action='record_evidence', evidence_id=uuid4(),
                    evidence_kind='payluk_verification'))
            assert wrong.value.status_code == 404
            from api.modules.support.models import StaffElevation
            from api.infrastructure.jobs.models import utcnow
            from datetime import timedelta
            elevation = db.get(StaffElevation, pair.session_id)
            elevation.verified_at = utcnow() - timedelta(minutes=10)
            elevation.expires_at = utcnow() - timedelta(seconds=1)
            db.flush()
            with pytest.raises(HTTPException) as expired:
                support.read(db, user, session, row.id)
            assert expired.value.status_code == 403
        finally:
            db.rollback()
            db.close()


def test_applied_payment_is_reviewed_without_undo(capture):
    from api.infrastructure.payluk_application import apply_capture
    cfg, now = verified(capture)
    db = capture[0][0]()
    try:
        apply_capture(db, capture[0][2], capture[1], config=cfg, now=now)
        attempt = db.get(PaymentAttempt, capture[1])
        assert attempt.state == 'confirmed'
        adverse(db, capture)
        assert sync(db, config=cfg) == 1
        assert attempt.state == 'confirmed'
        assert db.get(CheckoutOrder, attempt.order_id).status == 'paid'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == capture[1])) == 1
    finally:
        db.rollback()
        db.close()

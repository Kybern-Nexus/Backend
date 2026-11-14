"""Synthetic Payluk snapshots exercise the real transactional coordinator."""
# ruff: noqa: F401
from datetime import timedelta
from sqlalchemy import select, func
import pytest
from api.infrastructure.payluk_application import apply_capture
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint as Checkpoint
from api.modules.commerce.payment_models import PaymentAttempt, PaymentReceipt
from api.modules.commerce.order_models import CheckoutOrder
from verification.test_payluk_capture_workflow import capture, case, scenario, prepared, buyer_cart, chat, catalog, identity, work, API, step

pytestmark = pytest.mark.integration


def verified(capture):
    api = API(capture)
    assert step(capture, api)['state'] == 'pending'
    assert step(capture, api)['state'] == 'verified'
    with capture[0][0]() as db:
        at = db.get(Checkpoint, capture[1]).verified_at + timedelta(seconds=1)
    return capture[3].model_copy(update={'PAYLUK_STAGING_APPLY_ENABLED': True}), at


def test_application_disabled_by_default(capture):
    cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        with pytest.raises(CaptureNeedsReview):
            apply_capture(db, capture[0][2], capture[1], config=capture[3], now=at)
        assert db.get(PaymentAttempt, capture[1]).state == 'created'


def test_verified_capture_coordinates_once(capture):
    cfg, at = verified(capture)
    for _ in range(2):
        with capture[0][0].begin() as db:
            apply_capture(db, capture[0][2], capture[1], config=cfg, now=at)
    with capture[0][0]() as db:
        attempt = db.get(PaymentAttempt, capture[1])
        assert attempt.state == 'confirmed'
        assert db.get(CheckoutOrder, attempt.order_id).status == 'paid'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == attempt.id)) == 1


def test_stale_capture_cannot_allocate(capture):
    cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        with pytest.raises(CaptureNeedsReview):
            apply_capture(db, capture[0][2], capture[1], config=cfg, now=at + timedelta(minutes=20))
        assert db.get(PaymentAttempt, capture[1]).state == 'created'


def test_ledger_failure_rolls_back_financial_effects(capture, monkeypatch):
    from api.modules.commerce import ledger
    cfg, at = verified(capture)
    def fail(*args, **kwargs):
        raise RuntimeError('synthetic ledger failure')
    monkeypatch.setattr(ledger, 'record_result', fail)
    with capture[0][0].begin() as db:
        with pytest.raises(RuntimeError, match='synthetic ledger failure'):
            apply_capture(db, capture[0][2], capture[1], config=cfg, now=at)
        assert db.get(PaymentAttempt, capture[1]).state == 'created'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == capture[1])) == 0


@pytest.mark.parametrize('state,status', [('OPENED', 'DISPUTED'), ('CLOSED', 'COMPLETED'), ('OPENED', 'CLAIMED')])
def test_unavailable_custody_never_allocates(capture, state, status):
    api = API(capture)
    api.escrow_data.update(state=state, status=status)
    step(capture, api)
    step(capture, api)
    cfg = capture[3].model_copy(update={'PAYLUK_STAGING_APPLY_ENABLED': True})
    with capture[0][0].begin() as db:
        row = db.get(Checkpoint, capture[1])
        at = row.updated_at + timedelta(seconds=1)
        with pytest.raises(CaptureNeedsReview):
            apply_capture(db, capture[0][2], capture[1], config=cfg, now=at)
        assert db.get(PaymentAttempt, capture[1]).state == 'created'

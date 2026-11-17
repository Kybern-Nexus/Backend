"""Historical funding stays attributable without authorizing changed accounts."""
# ruff: noqa: F401
from datetime import timedelta
from sqlalchemy import select, func
import pytest
from verification.test_payluk_capture_workflow import capture, case, scenario, prepared, buyer_cart, chat, catalog, identity, work, API, step
from verification.test_payluk_application import verified
from verification.test_payluk_payment_races import queue, consume, assert_held_for_recovery, assert_balanced
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint as Checkpoint, PaylukCaptureApplication as Application
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import load_expected, historical_expected
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.jobs.models import utcnow
from api.modules.commerce.payment_models import PaymentAttempt, PaymentReceipt, PaymentRecovery, StockAllocation
from api.modules.catalog.models import CatalogVariant
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from verification.test_marketplace_cart import body
from fastapi import HTTPException
from api.v1.app.enums.enums import RoleType

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def restore_store_owner(capture):
    # Catalog teardown locates its own store by the original merchant. Restore
    # ownership even after a failed assertion; financial assertions run first.
    from api.modules.commerce.order_models import CheckoutOrder
    with capture[0][0]() as db:
        order = db.get(CheckoutOrder, db.get(PaymentAttempt, capture[1]).order_id)
        store_id = order.store_id
        owner_id = db.get(Store, store_id).owner_id
    try:
        yield
    finally:
        with capture[0][0].begin() as db:
            store = db.get(Store, store_id)
            if store:
                store.owner_id = owner_id


@pytest.mark.parametrize('change', ['buyer_phone', 'buyer_inactive', 'buyer_unverified', 'buyer_deleted', 'seller_phone', 'seller_inactive', 'seller_role', 'store_owner', 'customer_review'])
@pytest.mark.parametrize('timing', ['before_read', 'after_verification'])
def test_bound_payment_survives_account_change_as_recovery(capture, change, timing):
    cfg = capture[3].model_copy(update={'PAYLUK_STAGING_APPLY_ENABLED': True})
    if timing == 'after_verification':
        cfg, at = verified(capture)
    with capture[0][0].begin() as db:
        buyer = db.get(User, capture[0][2])
        seller = db.get(User, capture[0][1])
        if change == 'buyer_phone': buyer.phone = '08000000009'
        elif change == 'buyer_inactive': buyer.is_active = False
        elif change == 'buyer_unverified': buyer.email_verified = False
        elif change == 'buyer_deleted': buyer.deleted_at = utcnow()
        elif change == 'seller_phone': seller.phone = '08000000008'
        elif change == 'seller_inactive': seller.is_active = False
        elif change == 'seller_role': seller.role = RoleType.BUYER
        elif change == 'store_owner':
            from api.modules.commerce.order_models import CheckoutOrder
            order = db.get(CheckoutOrder, db.get(PaymentAttempt, capture[1]).order_id)
            db.get(Store, order.store_id).owner_id = buyer.id
        else: db.get(PaylukCustomerBinding, capture[4][0]).state = 'review'
    if timing == 'before_read':
        api = API(capture)
        assert step(capture, api)['state'] == 'pending'
        assert step(capture, api)['state'] == 'verified'
        with capture[0][0]() as db:
            at = db.get(Checkpoint, capture[1]).verified_at + timedelta(seconds=1)
    with capture[0][0].begin() as db:
        assert historical_expected(db, capture[0][2], capture[1], config=cfg).buyer_id == 'b' * 24
        with pytest.raises((CaptureNeedsReview, HTTPException)):
            load_expected(db, capture[0][2], capture[1], config=cfg)
    event = queue(capture, cfg, at)
    assert consume(capture, cfg, at, event) == 'completed'
    assert consume(capture, cfg, at, event) == 'completed'
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'recovery'
        assert db.get(PaymentAttempt, capture[1]).state == 'refund_required'
        assert db.get(CatalogVariant, body(capture[0]).variant_id).on_hand_base == 10
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == capture[1])) == 1
        assert_held_for_recovery(db, capture[1])
        assert_balanced(db, [capture[1]])


@pytest.mark.parametrize('change', ['buyer_customer', 'seller_customer', 'ciphertext', 'scope'])
def test_corrupt_or_replaced_identity_is_review_not_funding_authority(capture, change):
    cfg, at = verified(capture)
    event = queue(capture, cfg, at)
    with capture[0][0].begin() as db:
        binding = db.get(PaylukOrderBinding, capture[1])
        if change == 'buyer_customer': db.get(PaylukCustomerBinding, capture[4][0]).customer_id = '9' * 24
        elif change == 'seller_customer': db.get(PaylukCustomerBinding, capture[4][1]).customer_id = '8' * 24
        elif change == 'ciphertext': binding.encrypted_context = 'invalid'
        else: binding.credential_scope = '0' * 64
    assert consume(capture, cfg, at, event) == 'completed'
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'review'
        assert db.get(PaymentAttempt, capture[1]).state == 'created'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == capture[1])) == 0


def test_historical_binding_cannot_be_read_by_another_owner(capture):
    with capture[0][0].begin() as db:
        with pytest.raises(CaptureNeedsReview):
            historical_expected(db, capture[0][1], capture[1], config=capture[3])


def test_profile_restoration_after_recovery_does_not_reopen_fulfilment(capture):
    cfg, at = verified(capture)
    event = queue(capture, cfg, at)
    with capture[0][0].begin() as db:
        db.get(User, capture[0][2]).phone = '08000000009'
    assert consume(capture, cfg, at, event) == 'completed'
    with capture[0][0].begin() as db:
        db.get(User, capture[0][2]).phone = '08000000001'
    assert consume(capture, cfg, at + timedelta(minutes=10), event) == 'completed'
    with capture[0][0]() as db:
        assert db.get(Application, capture[1]).state == 'recovery'
        assert db.get(PaymentAttempt, capture[1]).state == 'refund_required'
        assert_held_for_recovery(db, capture[1])


def test_changed_account_recovery_keeps_ledger_failure_retryable(capture, monkeypatch):
    from api.modules.commerce import ledger
    from api.infrastructure.jobs.models import OutboxEvent, InboxReceipt
    cfg, at = verified(capture)
    event = queue(capture, cfg, at)
    with capture[0][0].begin() as db:
        db.get(User, capture[0][2]).is_active = False
    original = ledger.record_result
    def fail(*args, **kwargs):
        raise RuntimeError('synthetic ledger failure')
    monkeypatch.setattr(ledger, 'record_result', fail)
    assert consume(capture, cfg, at, event) == 'pending'
    with capture[0][0]() as db:
        assert db.get(PaymentAttempt, capture[1]).state == 'created'
        assert db.get(Application, capture[1]).state == 'queued'
        assert db.get(InboxReceipt, event) is None
        retry_at = db.get(OutboxEvent, event).available_at
    monkeypatch.setattr(ledger, 'record_result', original)
    assert consume(capture, cfg, retry_at, event) == 'completed'
    with capture[0][0]() as db:
        assert_held_for_recovery(db, capture[1])


def test_internal_recovery_instruction_cannot_relabel_other_providers(capture):
    from api.modules.commerce import payments
    from verification.test_payment_stock_coordination import evidence
    obs = evidence(capture[0], capture[1]).model_copy(update={'provider': 'synthetic_verified'})
    with capture[0][0].begin() as db:
        with pytest.raises(ValueError, match='Unsupported internal'):
            payments.observe(db, obs, capture_recovery_reason='binding_profile_changed')
        assert db.get(PaymentAttempt, capture[1]).state == 'created'

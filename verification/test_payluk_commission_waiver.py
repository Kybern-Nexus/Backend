"""Verification tests for Item 3.4: Waitlist 30-day 0% commission waiver reconciliation."""

import api.v1.database.registry  # noqa: F401
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

from api.infrastructure.payluk_api import CanonicalRecord, PaylukConfig
from api.infrastructure.payluk_commissions import apply_record
from api.modules.commerce.order_models import CheckoutOrder
from api.v1.app.store.models.store_model import Store


def _make_record(amount_ngn: int, merchandise_ngn: int, ref: str = "COM-123"):
    return CanonicalRecord(
        {
            "id": "c" * 24,
            "reference": ref,
            "transactionType": "commission",
            "creditType": "credit",
            "status": "success",
            "currency": "NGN",
            "amount": amount_ngn,
            "fee": 0,
            "environment": "test",
            "merchantId": 5704925620,
            "customerId": None,
            "createdAt": "2026-11-20T12:00:00+00:00",
            "escrowDetails": {
                "paymentToken": "PY_TESTTOKEN123",
                "escrowId": "e" * 24,
                "amount": merchandise_ngn,
            },
        }
    )


def test_waitlist_waiver_records_without_financial_hold():
    config = MagicMock()
    config.PAYLUK_MERCHANT_ID = 5704925620
    config.PAYLUK_STAGING_RECONCILIATION_ENABLED = True
    config.PAYLUK_STAGING_APPLY_ENABLED = True
    config.PAYLUK_ACTIVE_KEY_ID = "v1"
    config.PAYLUK_API_BASE_URL = "https://staging.api.payluk.ng"
    config.PAYLUK_CHECKOUT_BASE_URL = "https://staging.live.payluk.ng"
    config.PAYLUK_SECRET_KEY.get_secret_value.return_value = "sk_test_dummy"
    config.PAYLUK_PUBLIC_KEY.get_secret_value.return_value = "pk_test_dummy"
    config.PAYLUK_ENCRYPTION_KEYS.get_secret_value.return_value = '{"v1": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="}'

    order_id = uuid4()
    store_id = uuid4()
    owner_id = uuid4()
    attempt = MagicMock(id=uuid4(), order_id=order_id)
    item = MagicMock(
        id=uuid4(),
        commission_minor=0,
        terms={"commission_locked_at": "2026-11-20T11:00:00+00:00"},
    )
    expected = MagicMock(
        token="PY_TESTTOKEN123",
        escrow_id="e" * 24,
        merchant_id=5704925620,
        merchandise_minor=1000000,  # ₦10,000
    )

    mock_db = MagicMock()
    mock_db.scalar.return_value = None
    mock_db.get.side_effect = lambda cls, ident: (
        MagicMock(id=order_id, store_id=store_id)
        if cls is CheckoutOrder
        else MagicMock(id=store_id, owner_id=owner_id)
        if cls is Store
        else None
    )

    record = _make_record(amount_ngn=500, merchandise_ngn=10000)  # 5% = ₦500
    now = datetime(2026, 11, 20, 12, 5, 0, tzinfo=UTC)

    with (
        patch("api.infrastructure.payluk_commissions.configure"),
        patch("api.infrastructure.payluk_commissions.load", return_value=(attempt, item, expected)),
        patch("api.infrastructure.payluk_commissions.keyring"),
        patch("api.infrastructure.payluk_commissions.seal", return_value=b"sealed"),
        patch("api.infrastructure.payluk_commission_updates.history_requires_review", return_value=False),
        patch("api.infrastructure.payluk_commissions.benefits.merchant_status", return_value={"waiver_active": True}),
        patch("api.infrastructure.payluk_commissions.finance_cases.open_case") as open_case_mock,
    ):
        res = apply_record(mock_db, "MP-TEST-1", "COM-123", record, config, now)

    assert res["state"] == "recorded"
    assert res["amount_minor"] == 50000
    assert res["waived_commission_minor"] == 50000
    open_case_mock.assert_not_called()


def test_non_waitlist_mismatch_opens_financial_hold():
    config = MagicMock()
    config.PAYLUK_MERCHANT_ID = 5704925620
    config.PAYLUK_STAGING_RECONCILIATION_ENABLED = True
    config.PAYLUK_STAGING_APPLY_ENABLED = True
    config.PAYLUK_ACTIVE_KEY_ID = "v1"
    config.PAYLUK_API_BASE_URL = "https://staging.api.payluk.ng"
    config.PAYLUK_CHECKOUT_BASE_URL = "https://staging.live.payluk.ng"
    config.PAYLUK_SECRET_KEY.get_secret_value.return_value = "sk_test_dummy"
    config.PAYLUK_PUBLIC_KEY.get_secret_value.return_value = "pk_test_dummy"
    config.PAYLUK_ENCRYPTION_KEYS.get_secret_value.return_value = '{"v1": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="}'

    order_id = uuid4()
    store_id = uuid4()
    owner_id = uuid4()
    attempt = MagicMock(id=uuid4(), order_id=order_id)
    item = MagicMock(
        id=uuid4(),
        commission_minor=0,
        terms={"commission_locked_at": "2026-11-20T11:00:00+00:00"},
    )
    expected = MagicMock(
        token="PY_TESTTOKEN123",
        escrow_id="e" * 24,
        merchant_id=5704925620,
        merchandise_minor=1000000,
    )

    mock_db = MagicMock()
    mock_db.scalar.return_value = None
    mock_db.get.side_effect = lambda cls, ident: (
        MagicMock(id=order_id, store_id=store_id)
        if cls is CheckoutOrder
        else MagicMock(id=store_id, owner_id=owner_id)
        if cls is Store
        else None
    )

    record = _make_record(amount_ngn=500, merchandise_ngn=10000)
    now = datetime(2026, 11, 20, 12, 5, 0, tzinfo=UTC)

    with (
        patch("api.infrastructure.payluk_commissions.configure"),
        patch("api.infrastructure.payluk_commissions.load", return_value=(attempt, item, expected)),
        patch("api.infrastructure.payluk_commissions.keyring"),
        patch("api.infrastructure.payluk_commissions.seal", return_value=b"sealed"),
        patch("api.infrastructure.payluk_commission_updates.history_requires_review", return_value=False),
        patch("api.infrastructure.payluk_commissions.benefits.merchant_status", return_value={"waiver_active": False}),
        patch("api.infrastructure.payluk_commissions.finance_cases.open_case") as open_case_mock,
    ):
        res = apply_record(mock_db, "MP-TEST-1", "COM-123", record, config, now)

    assert res["state"] == "review"
    assert res["waived_commission_minor"] == 0
    open_case_mock.assert_called_once()


if __name__ == "__main__":
    test_waitlist_waiver_records_without_financial_hold()
    test_non_waitlist_mismatch_opens_financial_hold()
    print("ALL 2 COMMISSION WAIVER TESTS PASSED")

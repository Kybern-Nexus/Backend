import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from api.infrastructure.payluk_api import CanonicalRecord, PaylukAPIUnavailable
from api.infrastructure.payluk_payout import PaylukPayoutAdapter
from api.modules.commerce.payout_adapters import PayoutSubmission
from api.modules.commerce.payout_dispatch import ADAPTERS


def test_payluk_payout_adapter_registered():
    assert "payluk" in ADAPTERS
    assert ADAPTERS["payluk"].provider == "payluk"


def test_payluk_payout_submit_success():
    adapter_mock = AsyncMock()
    adapter_mock.create_withdrawal.return_value = CanonicalRecord(
        {"id": "w" * 24, "status": "pending", "reference": "WD-123456"}
    )
    adapter_mock.verify_payment.return_value = CanonicalRecord(
        {"id": "w" * 24, "status": "success", "reference": "WD-123456", "updatedAt": "2026-06-25T08:46:39.479Z"}
    )
    payout_adapter = PaylukPayoutAdapter(adapter=adapter_mock)

    bank_id = uuid4()
    binding_id = uuid4()

    mock_bank = SimpleNamespace(id=bank_id, binding_id=binding_id)
    mock_binding = SimpleNamespace(id=binding_id, customer_id="c" * 24)

    mock_db = MagicMock()

    def get_mock(model, ident):
        from api.infrastructure.payluk_models import PaylukCustomerBinding
        from api.infrastructure.payluk_seller_bank_models import PaylukSellerBank

        if model is PaylukSellerBank and ident == bank_id:
            return mock_bank
        if model is PaylukCustomerBinding and ident == binding_id:
            return mock_binding
        return None

    mock_db.get.side_effect = get_mock
    mock_session_factory = MagicMock()
    mock_session_factory.return_value.__enter__.return_value = mock_db
    payout_adapter.session_factory = mock_session_factory

    sub = PayoutSubmission(
        provider="payluk",
        reference="WD-123456",
        amount_minor=1000000,
        fee_minor=0,
        bank_net_minor=1000000,
        currency="NGN",
        beneficiary_token=f"payluk:bank:{bank_id}",
    )

    fake_bank_details = {
        "bankCode": "044",
        "accountNumber": "0123456789",
        "accountName": "Test Merchant",
        "bankName": "Access Bank",
    }

    with patch("api.infrastructure.payluk_payout.details", return_value=fake_bank_details):
        obs = asyncio.run(payout_adapter.submit(sub))

    assert obs.outcome == "succeeded"
    assert obs.provider == "payluk"
    assert obs.reference == "WD-123456"
    assert obs.amount_minor == 1000000
    assert obs.fee_minor == 0
    assert obs.bank_net_minor == 1000000
    assert obs.beneficiary_token == f"payluk:bank:{bank_id}"
    assert obs.operation_id == "w" * 24

    adapter_mock.create_withdrawal.assert_awaited_once_with(
        customer_id="c" * 24,
        amount_minor=1000000,
        bank_code="044",
        account_number="0123456789",
        account_name="Test Merchant",
        bank_name="Access Bank",
        reference="WD-123456",
    )
    adapter_mock.verify_payment.assert_awaited_once_with("WD-123456", customer_id="c" * 24)


def test_payluk_payout_submit_failed():
    adapter_mock = AsyncMock()
    adapter_mock.create_withdrawal.return_value = CanonicalRecord(
        {"id": "w" * 24, "status": "pending", "reference": "WD-123456"}
    )
    adapter_mock.verify_payment.return_value = CanonicalRecord(
        {"id": "w" * 24, "status": "failed", "reference": "WD-123456"}
    )
    payout_adapter = PaylukPayoutAdapter(adapter=adapter_mock)

    bank_id = uuid4()
    binding_id = uuid4()

    mock_bank = SimpleNamespace(id=bank_id, binding_id=binding_id)
    mock_binding = SimpleNamespace(id=binding_id, customer_id="c" * 24)

    mock_db = MagicMock()

    def get_mock(model, ident):
        from api.infrastructure.payluk_models import PaylukCustomerBinding
        from api.infrastructure.payluk_seller_bank_models import PaylukSellerBank

        if model is PaylukSellerBank and ident == bank_id:
            return mock_bank
        if model is PaylukCustomerBinding and ident == binding_id:
            return mock_binding
        return None

    mock_db.get.side_effect = get_mock
    mock_session_factory = MagicMock()
    mock_session_factory.return_value.__enter__.return_value = mock_db
    payout_adapter.session_factory = mock_session_factory

    sub = PayoutSubmission(
        provider="payluk",
        reference="WD-123456",
        amount_minor=500000,
        fee_minor=0,
        bank_net_minor=500000,
        currency="NGN",
        beneficiary_token=f"payluk:bank:{bank_id}",
    )

    fake_bank_details = {
        "bankCode": "058",
        "accountNumber": "0987654321",
        "accountName": "Test Merchant 2",
        "bankName": "GTBank",
    }

    with patch("api.infrastructure.payluk_payout.details", return_value=fake_bank_details):
        obs = asyncio.run(payout_adapter.submit(sub))

    assert obs.outcome == "failed"
    assert obs.returned_minor == 500000


def test_payluk_payout_lookup():
    adapter_mock = AsyncMock()
    adapter_mock.transaction.return_value = CanonicalRecord(
        {"id": "t" * 24, "status": "success", "reference": "WD-123456", "updatedAt": "2026-06-25T08:46:39.479Z"}
    )
    payout_adapter = PaylukPayoutAdapter(adapter=adapter_mock)

    bank_id = uuid4()
    binding_id = uuid4()

    mock_payout = SimpleNamespace(
        reference="WD-123456",
        beneficiary_token=f"payluk:bank:{bank_id}",
        amount_minor=200000,
        fee_minor=0,
        bank_net_minor=200000,
        currency="NGN",
    )
    mock_bank = SimpleNamespace(id=bank_id, binding_id=binding_id)
    mock_binding = SimpleNamespace(id=binding_id, customer_id="c" * 24)

    mock_db = MagicMock()
    mock_db.scalar.return_value = mock_payout

    def get_mock(model, ident):
        from api.infrastructure.payluk_models import PaylukCustomerBinding
        from api.infrastructure.payluk_seller_bank_models import PaylukSellerBank

        if model is PaylukSellerBank and ident == bank_id:
            return mock_bank
        if model is PaylukCustomerBinding and ident == binding_id:
            return mock_binding
        return None

    mock_db.get.side_effect = get_mock
    mock_session_factory = MagicMock()
    mock_session_factory.return_value.__enter__.return_value = mock_db
    payout_adapter.session_factory = mock_session_factory

    fake_bank_details = {
        "bankCode": "058",
        "accountNumber": "0987654321",
        "accountName": "Test Merchant 2",
        "bankName": "GTBank",
    }

    with patch("api.infrastructure.payluk_payout.details", return_value=fake_bank_details):
        obs = asyncio.run(payout_adapter.lookup("WD-123456"))

    assert obs is not None
    assert obs.outcome == "succeeded"
    assert obs.reference == "WD-123456"
    assert obs.amount_minor == 200000
    adapter_mock.transaction.assert_awaited_once_with("WD-123456", customer_id="c" * 24)

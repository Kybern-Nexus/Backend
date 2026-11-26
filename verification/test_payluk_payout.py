"""Payout success requires customer-scoped canonical bank transaction evidence."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from pydantic import SecretStr

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_api import CanonicalRecord, PaylukAPIUnavailable
from api.infrastructure.payluk_payout import PaylukPayoutAdapter
from api.modules.commerce.payout_adapters import PayoutSubmission
from api.modules.commerce.payout_dispatch import ADAPTERS


@pytest.fixture
def payout_case():
    bank = {
        "bankCode": "058",
        "accountNumber": "0123456789",
        "accountName": "Merchant",
        "bankName": "Bank",
    }
    request = PayoutSubmission(
        "payluk", "WD-recovery", 1001075, 1075, 1000000, "NGN", f"payluk:bank:{uuid4()}"
    )
    cfg = SimpleNamespace(
        PAYLUK_VERIFICATION_TIMEOUT_SECONDS=1,
        PAYLUK_MERCHANT_ID=42,
        PAYLUK_SECRET_KEY=SecretStr("sk_test_synthetic"),
        PAYLUK_PUBLIC_KEY=SecretStr("pk_test_synthetic"),
        PAYLUK_API_BASE_URL="https://staging.api.payluk.ng",
        PAYLUK_CHECKOUT_BASE_URL="https://staging.live.payluk.ng",
    )
    api = AsyncMock()
    api.create_withdrawal.return_value = CanonicalRecord(
        {"id": "a" * 24, "reference": request.reference}
    )
    # An execution acknowledgement is deliberately insufficient on its own.
    api.verify_payment.return_value = CanonicalRecord({"status": "success"})

    def transaction(*args, **kwargs):
        return CanonicalRecord(
            {
                "id": "a" * 24,
                "reference": request.reference,
                "transactionType": "withdrawal",
                "creditType": "debit",
                "currency": "NGN",
                "amount": 10000,
                "fee": Decimal("10.75"),
                "status": "success",
                "customerId": "c" * 24,
                "withdrawalDetails": bank.copy(),
                "updatedAt": utcnow().isoformat(),
                "merchantId": 42,
                "environment": "test",
            }
        )

    api.transaction.side_effect = transaction
    factory = MagicMock()
    row = SimpleNamespace(
        **request.__dict__,
        created_at=utcnow() - timedelta(hours=1),
        external_operation_id=None,
    )
    factory.return_value.__enter__.return_value.scalar.return_value = row
    adapter = PaylukPayoutAdapter(cfg, adapter=api, session_factory=factory)
    with (
        patch.object(adapter, "_resolve_details", return_value=("c" * 24, bank)),
        patch.object(
            adapter, "_prepared_quote", return_value=("a" * 24, row.created_at)
        ),
    ):
        yield adapter, api, request, row, transaction


def test_payluk_payout_adapter_registered():
    assert ADAPTERS["payluk"].provider == "payluk"


@pytest.mark.parametrize("action", ["submit", "lookup"])
@pytest.mark.parametrize("state", ["success", "pending", "failed", "reversed"])
def test_exact_canonical_withdrawal_is_required(payout_case, action, state):
    adapter, api, request, _, record = payout_case

    def canonical(*args, **kwargs):
        data = record().data
        data["status"] = (
            "pending"
            if action == "submit" and not api.verify_payment.await_count
            else state
        )
        return CanonicalRecord(data)

    api.transaction.side_effect = canonical
    result = asyncio.run(
        adapter.submit(request)
        if action == "submit"
        else adapter.lookup(request.reference)
    )
    assert result.outcome == ("succeeded" if state == "success" else state)
    assert result.returned_minor == (
        request.amount_minor if state in {"failed", "reversed"} else None
    )
    assert result.bank_net_minor == request.bank_net_minor
    assert api.transaction.await_count == (2 if action == "submit" else 1)
    api.transaction.assert_awaited_with(request.reference, customer_id="c" * 24)
    api.create_withdrawal.assert_not_awaited()
    assert api.verify_payment.await_count == (1 if action == "submit" else 0)


@pytest.mark.parametrize("action", ["submit", "lookup"])
@pytest.mark.parametrize(
    "change",
    [
        {"amount": 9999},
        {"amount": 10000.0},
        {"fee": 10},
        {"currency": "USD"},
        {"customerId": "f" * 24},
        {"reference": "WD-other"},
        {"id": "invalid"},
        {"transactionType": "escrow"},
        {"creditType": "credit"},
        {"environment": "live"},
        {"merchantId": 43},
        {"status": "completed"},
        {"updatedAt": None, "createdAt": None},
        {"updatedAt": "2020-01-01T00:00:00+00:00"},
        {"withdrawalDetails": {"bankCode": "044", "accountNumber": "9999999999"}},
    ],
)
@pytest.mark.parametrize("state", ["success", "failed", "reversed"])
def test_wrong_or_incomplete_bank_receipt_never_completes(
    payout_case, action, change, state
):
    adapter, api, request, _, record = payout_case
    data = record().data
    data["status"] = state
    data.update(change)
    api.transaction.side_effect = None
    api.transaction.return_value = CanonicalRecord(data)
    if action == "submit":
        with pytest.raises((ValueError, TypeError)):
            asyncio.run(adapter.submit(request))
    else:
        assert asyncio.run(adapter.lookup(request.reference)) is None


def test_lookup_rejects_changed_operation_identity(payout_case):
    adapter, _, request, row, _ = payout_case
    row.external_operation_id = "b" * 24
    assert asyncio.run(adapter.lookup(request.reference)) is None


@pytest.mark.parametrize("owned", [False, True])
@pytest.mark.parametrize("result", ["unavailable", "timeout", "pending", "success"])
def test_lookup_never_creates_or_verifies_a_withdrawal(payout_case, owned, result):
    adapter, api, request, _, record = payout_case
    if result in {"unavailable", "timeout"}:
        api.transaction.side_effect = (
            PaylukAPIUnavailable() if result == "unavailable" else TimeoutError()
        )
    else:
        data = record().data
        data["status"] = result
        api.transaction.side_effect = None
        api.transaction.return_value = CanonicalRecord(data)
    if owned:
        adapter.adapter = None

    async def recover():
        return [await adapter.lookup(request.reference) for _ in range(2)]

    with (
        patch(
            "api.infrastructure.payluk_payout.staging_config",
            return_value=adapter.config,
        ),
        patch("api.infrastructure.payluk_payout.StagingAPI", return_value=api),
    ):
        observations = asyncio.run(recover())
    if result in {"unavailable", "timeout"}:
        assert observations == [None, None]
    else:
        assert all(
            o.outcome == ("succeeded" if result == "success" else "pending")
            for o in observations
        )
    assert api.transaction.await_count == 2
    api.create_withdrawal.assert_not_awaited()
    api.verify_payment.assert_not_awaited()
    assert api.close.await_count == (2 if owned else 0)

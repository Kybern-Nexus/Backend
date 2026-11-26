"""No sender acknowledgement, unrelated wallet receipt or imprecise amount is cash."""

import asyncio
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal

import httpx
import pytest

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import StagingConfig
from api.modules.buyer_wallet import transfers
from api.modules.buyer_wallet.provider import WalletAPI


def test_wallet_transfer_supports_one_kobo_and_scopes_recipient_checks():
    async def exercise():
        calls = []

        def handle(request):
            calls.append(request)
            return httpx.Response(200, json={"status": 200, "data": {}})

        api = WalletAPI(
            StagingConfig("sk_test_synthetic", "pk_test_synthetic"),
            transport=httpx.MockTransport(handle),
        )
        try:
            await api.customer("b" * 24)
            await api.verify_phone("c" * 24, "08000000001")
            await api.transfer_intent(
                "c" * 24,
                "MFsynthetic",
                1,
                {
                    "phone": "08000000001",
                    "name": "Synthetic Buyer",
                    "narration": "Refund MFsynthetic",
                },
            )
        finally:
            await api.close()
        assert "customer-id" not in calls[0].headers
        assert calls[1].headers["customer-id"] == "c" * 24
        assert calls[2].headers["customer-id"] == "c" * 24
        assert b'"amount":0.01' in calls[2].content
        assert b'"transactionType":"wallet_transfer"' in calls[2].content
        assert calls[2].url.path == "/v1/payment/create-intent"

    asyncio.run(exercise())


def receipt_case(direction="credit"):
    now = utcnow()
    wallet = {
        "phone": "08000000001",
        "name": "Synthetic Buyer",
        "narration": "Refund MFsynthetic",
    }
    data = {
        "id": "a" * 24,
        "reference": "MFsynthetic",
        "transactionType": "wallet_transfer",
        "creditType": direction,
        "currency": "NGN",
        "amount": Decimal("200.00"),
        "fee": 0,
        "status": "success",
        "customerId": "b" * 24,
        "merchantId": 42,
        "environment": "test",
        "walletDetails": wallet.copy(),
        "updatedAt": now.isoformat(),
    }
    args = dict(
        reference="MFsynthetic",
        customer_id="b" * 24,
        amount_minor=20000,
        direction=direction,
        wallet=wallet,
        earliest=now - timedelta(seconds=1),
        now=now,
        merchant_id=42,
        environment="test",
        fee_minor=0,
        operation_id="a" * 24,
    )
    return data, args


def test_exact_credit_and_debit_receipts_have_independent_direction():
    for direction in ["credit", "debit"]:
        data, args = receipt_case(direction)
        ident, fee, state, _ = transfers.receipt(data, **args)
        assert (ident, fee, state) == ("a" * 24, 0, "success")


@pytest.mark.parametrize(
    "problem",
    [
        "reference",
        "customer",
        "merchant",
        "environment",
        "amount",
        "float",
        "currency",
        "fee",
        "phone",
        "name",
        "memo",
        "direction",
        "operation",
        "timestamp",
        "future",
        "stale",
    ],
)
def test_unmatched_receipt_never_becomes_buyer_cash(problem):
    data, args = receipt_case()
    change = {
        "reference": {"reference": "another"},
        "customer": {"customerId": "c" * 24},
        "merchant": {"merchantId": 43},
        "environment": {"environment": "live"},
        "amount": {"amount": "199.99"},
        "float": {"amount": 200.0},
        "currency": {"currency": "USD"},
        "fee": {"fee": 1},
        "direction": {"creditType": "debit"},
        "operation": {"id": "d" * 24},
        "timestamp": {"updatedAt": None},
        "future": {"updatedAt": (args["now"] + timedelta(seconds=1)).isoformat()},
        "stale": {"updatedAt": (args["earliest"] - timedelta(seconds=1)).isoformat()},
    }
    if problem in {"phone", "name", "memo"}:
        data["walletDetails"][
            {"phone": "phone", "name": "name", "memo": "narration"}[problem]
        ] = "wrong"
    else:
        data.update(change[problem])
    with pytest.raises((ValueError, TypeError)):
        transfers.receipt(data, **args)


def test_recipient_id_status_and_verified_phone_are_bound_to_original_buyer():
    customer = {
        "id": "b" * 24,
        "status": "active",
        "firstname": "Synthetic",
        "lastname": "Buyer",
        "phone": "+2348000000001",
    }
    expected = transfers.recipient(customer, "b" * 24)
    assert expected == {"phone": "08000000001", "name": "Synthetic Buyer"}
    transfers.verified_phone(expected, expected)
    for field, value in [("id", "c" * 24), ("status", "blocked"), ("phone", "invalid")]:
        altered = deepcopy(customer)
        altered[field] = value
        with pytest.raises(ValueError):
            transfers.recipient(altered, "b" * 24)
    with pytest.raises(ValueError):
        transfers.verified_phone(
            {"phone": "08000000002", "name": "Synthetic Buyer"}, expected
        )


def test_stale_refund_confirmation_explains_the_correct_action():
    from types import SimpleNamespace
    from fastapi import HTTPException
    from api.modules.buyer_wallet.http import recent

    request = SimpleNamespace(
        state=SimpleNamespace(
            browser_session=SimpleNamespace(
                authenticated_at=utcnow() - timedelta(minutes=16)
            )
        )
    )
    with pytest.raises(HTTPException) as denied:
        recent(request, "confirming this refund payment")
    assert denied.value.status_code == 403
    assert denied.value.detail == "Sign in again before confirming this refund payment"

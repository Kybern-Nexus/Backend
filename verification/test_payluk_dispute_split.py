"""Verification tests for Payluk dispute resolution, partial split execution, and envelope parsing."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

from api.infrastructure.payluk_api import CanonicalRecord, PaylukConfig, StagingAPI
from api.modules.buyer_wallet import contracts
from api.modules.buyer_wallet.provider import WalletAPI


def test_wallet_api_refund_full():
    config = PaylukConfig(
        secret_key="sk_test_dummy",
        public_key="pk_test_dummy",
        base_url="https://staging.api.payluk.ng",
        checkout_base_url="https://staging.live.payluk.ng",
    )
    api = WalletAPI(config)
    api._request = AsyncMock(return_value={"status": "REFUNDED"})
    asyncio.run(api.refund("6aff39319be728929f4a9cdd"))
    api._request.assert_awaited_once()
    args, kwargs = api._request.call_args
    assert args[0] == "POST"
    assert args[1] == "/v1/escrow/dispute/resolve/6aff39319be728929f4a9cdd"
    assert kwargs["files"]["status"] == (None, "REFUNDED")
    assert kwargs["files"]["additionalFeeRefundable"] == (None, "true")


def test_wallet_api_refund_split():
    config = PaylukConfig(
        secret_key="sk_test_dummy",
        public_key="pk_test_dummy",
        base_url="https://staging.api.payluk.ng",
        checkout_base_url="https://staging.live.payluk.ng",
    )
    api = WalletAPI(config)
    api._request = AsyncMock(return_value={"status": "SPLIT"})
    asyncio.run(
        api.refund(
            "6aff39319be728929f4a9cdd",
            status="SPLIT",
            resolution="Approved MartsPlaza partial order refund",
            seller_amount_minor=710000,
            buyer_amount_minor=711000,
            additional_fee_refundable=False,
        )
    )
    args, kwargs = api._request.call_args
    assert args[0] == "POST"
    assert args[1] == "/v1/escrow/dispute/resolve/6aff39319be728929f4a9cdd"
    assert kwargs["files"]["status"] == (None, "SPLIT")
    assert kwargs["files"]["sellerAmount"] == (None, "7100.00")
    assert kwargs["files"]["buyerAmount"] == (None, "7110.00")
    assert kwargs["files"]["additionalFeeRefundable"] == (None, "false")


def test_transaction_unwraps_envelope():
    config = PaylukConfig(
        secret_key="sk_test_dummy",
        public_key="pk_test_dummy",
        base_url="https://staging.api.payluk.ng",
        checkout_base_url="https://staging.live.payluk.ng",
    )
    api = StagingAPI(config)
    api._request = AsyncMock(
        return_value={
            "pagination": {"count": 1, "pages": 1, "total": 1},
            "data": [{"id": "a" * 24, "reference": "mpo-12345", "status": "success"}],
        }
    )
    rec = asyncio.run(api.transaction("mpo-12345", customer_id="b" * 24))
    assert isinstance(rec, CanonicalRecord)
    assert rec.data["reference"] == "mpo-12345"


def test_contracts_credit_accepts_partial_split():
    data = {
        "id": "a" * 24,
        "transactionType": "escrow",
        "creditType": "credit",
        "status": "success",
        "currency": "NGN",
        "amount": 7110,
        "escrowDetails": {"paymentToken": "PY_TEST123"},
    }
    ident, amount = contracts.credit(
        data, token="PY_TEST123", customer_id="b" * 24, expected_minor=1450000
    )
    assert ident == "a" * 24
    assert amount == 711000


if __name__ == "__main__":
    test_wallet_api_refund_full()
    test_wallet_api_refund_split()
    test_transaction_unwraps_envelope()
    test_contracts_credit_accepts_partial_split()
    print("ALL 4 DISPUTE SPLIT TESTS PASSED")

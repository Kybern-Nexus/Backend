"""Provider facts cannot turn gross refunds or ambiguous responses into cash."""

import asyncio
import json
from copy import deepcopy
from decimal import Decimal

import httpx
import pytest

from api.infrastructure.payluk import StagingConfig
from api.modules.buyer_wallet import contracts
from api.modules.buyer_wallet.provider import WalletAPI


def credit():
    return {
        "id": "a" * 24,
        "transactionType": "escrow",
        "creditType": "credit",
        "status": "success",
        "currency": "NGN",
        "amount": 9800,
        "fee": 200,
        "escrowDetails": {"paymentToken": "PY_synthetic"},
    }


def test_original_fee_is_not_spendable_wallet_cash():
    _, actual = contracts.credit(
        credit(), token="PY_synthetic", customer_id="b" * 24, expected_minor=1000000
    )
    assert actual == 980000  # Do not subtract the already-retained fee again.


@pytest.mark.parametrize(
    "change",
    [
        {"amount": 10001},
        {"amount": True},
        {"amount": 98.1},
        {"creditType": "debit"},
        {"status": "pending"},
        {"currency": "USD"},
        {"customerId": "c" * 24},
        {"escrowDetails": {"paymentToken": "PY_someoneelse"}},
        {"id": "invalid"},
    ],
)
def test_unrelated_or_inexact_credit_is_rejected(change):
    row = credit()
    row.update(change)
    with pytest.raises(ValueError):
        contracts.credit(
            row, token="PY_synthetic", customer_id="b" * 24, expected_minor=1000000
        )


def test_money_is_sent_as_exact_json_number_with_customer_scope():
    async def main():
        calls = []

        def handler(request):
            calls.append(request)
            data = json.loads(request.content, parse_float=Decimal)
            assert data["amount"] == Decimal("90071992547409.91")
            assert request.headers["customer-id"] == "b" * 24
            assert request.headers["content-type"] == "application/json"
            return httpx.Response(200, json={"status": 200, "data": {}})

        api = WalletAPI(
            StagingConfig("sk_test_synthetic", "pk_test_synthetic"),
            transport=httpx.MockTransport(handler),
        )
        try:
            await api.intent(
                "b" * 24, "MWsynthetic", 9007199254740991, {"bankCode": "001"}
            )
        finally:
            await api.close()
        assert len(calls) == 1

    asyncio.run(main())


def test_withdrawal_matches_fee_and_every_beneficiary_field():
    bank = {
        "accountName": "Synthetic Buyer",
        "accountNumber": "0000000000",
        "bankCode": "001",
        "bankName": "Test bank",
    }
    data = {
        "id": "d" * 24,
        "reference": "MWsynthetic",
        "transactionType": "withdrawal",
        "creditType": "debit",
        "currency": "NGN",
        "status": "success",
        "amount": 1000,
        "fee": Decimal("10.75"),
        "withdrawalDetails": bank,
    }
    assert contracts.withdrawal(
        data,
        reference="MWsynthetic",
        customer_id="b" * 24,
        bank=bank,
        amount_minor=100000,
        provider_id="d" * 24,
        fee_minor=1075,
    ) == ("d" * 24, 1075, "success")
    for key in bank:
        altered = deepcopy(data)
        altered["withdrawalDetails"][key] = "changed"
        with pytest.raises(ValueError):
            contracts.withdrawal(
                altered,
                reference="MWsynthetic",
                customer_id="b" * 24,
                bank=bank,
                amount_minor=100000,
                provider_id="d" * 24,
                fee_minor=1075,
            )

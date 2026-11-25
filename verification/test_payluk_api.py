import asyncio
from decimal import Decimal
import json

import httpx
import pytest

from api.infrastructure.payluk import StagingConfig
from api.infrastructure.payluk_api import StagingAPI, PaylukAPIUnavailable, major_units, minor_units
from api.infrastructure.payluk_json import canonical


@pytest.mark.parametrize("value,expected", [(0, 0), ("100.20", 10020), (Decimal("0.01"), 1), ("1000", 100000), ("90071992547409.91", 9007199254740991)])
def test_exact_ngn_conversion(value, expected):
    assert minor_units(value) == expected
    assert minor_units(major_units(expected)) == expected


@pytest.mark.parametrize("value", [True, 1.2, "-1", "NaN", "Infinity", "0.001", "90071992547409.92", "1.000000000000000000000000000001"])
def test_invalid_or_inexact_amount_never_rounds_to_a_payable_value(value):
    with pytest.raises(ValueError):
        minor_units(value)


def test_canonical_json_does_not_round_long_provider_decimals():
    value = Decimal("0.123456789012345678901234567890123456789")
    assert json.loads(canonical({"amount": value}), parse_float=Decimal)["amount"] == value


def api(handler):
    return StagingAPI(StagingConfig("sk_test_synthetic", "pk_test_synthetic"), transport=httpx.MockTransport(handler))


def test_read_only_reconciliation_uses_get_and_preserves_provider_precision():
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.path.startswith("/v1/escrow/verify/"):
            return httpx.Response(200, content=b'{"status":200,"data":{"id":"aaaaaaaaaaaaaaaaaaaaaaaa","amount":100.20}}')
        return httpx.Response(200, json={"status": 200, "data": [{"id": "b" * 24, "reference": "synthetic-order"}]})

    async def run():
        adapter = api(handle)
        try:
            assert (await adapter.escrow("PY_synthetic")).data["amount"] == Decimal("100.20")
            await adapter.transaction("synthetic-order", customer_id="a" * 24)
            await adapter.transaction("synthetic-order")
        finally:
            await adapter.close()

    asyncio.run(run())
    assert all(r.method == "GET" for r in requests)
    assert requests[1].url.path == "/v1/payment/history"
    assert requests[1].headers["customer-id"] == "a" * 24
    assert requests[2].url.path == "/v1/merchant/transactions"
    assert "customer-id" not in requests[2].headers
    assert all("verify-payment" not in r.url.path for r in requests)


@pytest.mark.parametrize("status,body", [(302, b""), (429, b"private error"), (500, b"private error"), (200, b'{"status":200,"status":201,"data":{}}'), (200, b'{"status":200,"data":{"amount":NaN}}'), (200, b"x" * 262145)])
def test_provider_error_redirect_or_ambiguous_payload_is_not_retried_or_echoed(status, body):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, content=body, headers={"Location": "https://evil.example", "Retry-After": "120"})

    async def run():
        adapter = api(handle)
        try:
            with pytest.raises(PaylukAPIUnavailable) as error:
                await adapter.escrow("PY_synthetic")
            assert "private error" not in str(error.value)
            if status == 429:
                assert error.value.retry_after == 120
        finally:
            await adapter.close()

    asyncio.run(run())
    assert len(calls) == 1


def test_confirm_delivery_uses_post_and_buyer_customer_id():
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "POST"
        assert request.url.path == "/v1/escrow/confirm-payment/" + ("c" * 24)
        assert request.headers["customer-id"] == "b" * 24
        return httpx.Response(200, json={"status": 200, "data": {"id": "c" * 24, "status": "COMPLETED"}})

    async def run():
        adapter = api(handle)
        try:
            record = await adapter.confirm_delivery("c" * 24, buyer_id="b" * 24)
            assert record.data["status"] == "COMPLETED"
        finally:
            await adapter.close()

    asyncio.run(run())
    assert len(calls) == 1


def test_claim_funds_uses_get_and_seller_customer_id():
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.url.path == "/v1/escrow/claim-funds/PY_synthetic_token"
        assert request.headers["customer-id"] == "d" * 24
        return httpx.Response(200, json={"status": 200, "data": {"paymentToken": "PY_synthetic_token", "status": "CLAIMED"}})

    async def run():
        adapter = api(handle)
        try:
            record = await adapter.claim_funds("PY_synthetic_token", seller_id="d" * 24)
            assert record.data["status"] == "CLAIMED"
        finally:
            await adapter.close()

    asyncio.run(run())
    assert len(calls) == 1


def test_resolve_dispute_omits_customer_id_and_sends_multipart():
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "POST"
        assert request.url.path == "/v1/escrow/dispute/resolve/" + ("e" * 24)
        assert "customer-id" not in request.headers
        assert b'name="status"\r\n\r\nREFUNDED' in request.content
        assert b'name="resolution"\r\n\r\nOrder cancelled before dispatch' in request.content
        assert b'name="additionalFeeRefundable"\r\n\r\ntrue' in request.content
        return httpx.Response(200, json={"status": 200, "data": {"id": "e" * 24, "status": "REFUNDED"}})

    async def run():
        adapter = api(handle)
        try:
            record = await adapter.resolve_dispute(
                "e" * 24,
                status="REFUNDED",
                resolution="Order cancelled before dispatch",
                additional_fee_refundable=True,
            )
            assert record.data["status"] == "REFUNDED"
        finally:
            await adapter.close()

    asyncio.run(run())
    assert len(calls) == 1


def test_create_withdrawal_sends_json_intent_with_customer_id():
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "POST"
        assert request.url.path == "/v1/payment/create-intent"
        assert request.headers["customer-id"] == "a" * 24
        body = json.loads(request.content, parse_float=Decimal)
        assert body["transactionType"] == "withdrawal"
        assert isinstance(body["amount"], (int, Decimal))
        assert body["amount"] == Decimal("15000.00")
        assert body["withdrawalDetails"]["bankCode"] == "058"
        assert body["withdrawalDetails"]["accountNumber"] == "0123456789"
        return httpx.Response(201, json={"status": 201, "data": {"reference": body["reference"]}})

    async def run():
        adapter = api(handle)
        try:
            record = await adapter.create_withdrawal(
                customer_id="a" * 24,
                amount_minor=1500000,
                bank_code="058",
                account_number="0123456789",
                account_name="Test Merchant",
                bank_name="GTBank",
            )
            assert "reference" in record.data
        finally:
            await adapter.close()

    asyncio.run(run())
    assert len(calls) == 1


def test_unfunded_escrow_uses_seller_fee_policy_exact_ngn_and_single_quantity():
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "POST" and request.url.path == "/v1/escrow/create"
        assert request.headers["customer-id"] == "a" * 24
        assert b"1000.01" in request.content
        assert b'name="whoPays"\r\n\r\nseller' in request.content
        assert b'name="totalQuantity"\r\n\r\n1' in request.content
        return httpx.Response(201, json={"status": 201, "data": {"id": "b" * 24}})

    async def run():
        adapter = api(handle)
        try:
            await adapter.create_standard(seller_id="a" * 24, amount_minor=100001, purpose="Synthetic probe")
            with pytest.raises(ValueError):
                await adapter.create_standard(seller_id="a" * 24, amount_minor=99999, purpose="Synthetic probe")
        finally:
            await adapter.close()

    asyncio.run(run())
    assert len(calls) == 1

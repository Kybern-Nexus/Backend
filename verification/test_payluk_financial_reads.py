"""Seller credit discovery uses authenticated, bounded, read-only history."""

import asyncio
from datetime import UTC, datetime

import httpx
import pytest

from api.infrastructure.payluk import StagingConfig
from api.infrastructure.payluk_api import PaylukAPIUnavailable, StagingAPI


@pytest.mark.parametrize("mode", ["one", "missing", "duplicate", "paginated"])
def test_seller_credit_is_selected_by_token_not_buyers_reference(mode):
    calls = []
    credit = {
        "id": "a" * 24,
        "reference": "provider-generated-credit-reference",
        "transactionType": "escrow",
        "creditType": "credit",
        "escrowDetails": {"paymentToken": "PY_synthetic"},
    }

    def handler(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.url.path == "/v1/payment/history"
        assert request.headers["customer-id"] == "c" * 24
        assert request.url.params["fromDate"] == "2026-11-24"
        assert request.url.params["type"] == "escrow"
        records = [dict(credit, creditType="debit")]
        if mode != "missing":
            records.append(credit)
        if mode == "duplicate":
            records.append(dict(credit, id="b" * 24))
        payload = (
            {"data": records, "pagination": {}} if mode == "paginated" else records
        )
        return httpx.Response(200, json={"status": 200, "data": payload})

    async def run():
        api = StagingAPI(
            StagingConfig("sk_test_synthetic", "pk_test_synthetic"),
            transport=httpx.MockTransport(handler),
        )
        try:
            if mode == "one":
                record = await api.escrow_credit(
                    "PY_synthetic",
                    customer_id="c" * 24,
                    created_at=datetime(2026, 11, 24, tzinfo=UTC),
                )
                assert record.data["reference"] == "provider-generated-credit-reference"
            else:
                with pytest.raises(PaylukAPIUnavailable):
                    await api.escrow_credit(
                        "PY_synthetic",
                        customer_id="c" * 24,
                        created_at=datetime(2026, 11, 24, tzinfo=UTC),
                    )
        finally:
            await api.close()

    asyncio.run(run())
    assert len(calls) == 1

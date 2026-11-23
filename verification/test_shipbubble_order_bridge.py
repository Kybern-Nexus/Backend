from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from api.infrastructure.payluk_api import CanonicalRecord
from api.infrastructure.payluk_checkout_service import context as payluk_context
from api.modules.shipping.schemas import Book


def test_create_standard_includes_additional_fee():
    import asyncio
    from api.infrastructure.payluk import PaylukConfig
    from api.infrastructure.payluk_api import StagingAPI

    cfg = PaylukConfig(
        secret_key="sk_test_" + "a" * 32,
        public_key="pk_test_" + "a" * 32,
        base_url="https://staging.api.payluk.ng",
    )
    api = StagingAPI(cfg)
    api._request = AsyncMock(return_value={"id": "a" * 24, "paymentToken": "PY_test_token"})
    try:
        rec = asyncio.run(
            api.create_standard(
                seller_id="b" * 24,
                amount_minor=2250000,
                purpose="Test product · Test store",
                max_delivery_days=7,
                additional_fee_minor=250000,
            )
        )
        assert rec.data["id"] == "a" * 24
        call_kwargs = api._request.call_args.kwargs
        files = call_kwargs["files"]
        assert files["amount"] == (None, "22500.00")
        assert files["additionalFee"] == (None, "2500.00")
    finally:
        asyncio.run(api.close())


def test_payluk_context_allows_delivery_fee():
    buyer_id = uuid4()
    seller_id = uuid4()
    store_id = uuid4()
    order_id = uuid4()

    mock_order = SimpleNamespace(
        id=order_id,
        store_id=store_id,
        buyer_id=buyer_id,
        snapshot={
            "items": [{"key": "line-1", "total_minor": 2250000}],
            "fulfilment": {"method": "delivery"},
            "fulfilment_fee_minor": 250000,
            "known_total_minor": 2500000,
        },
        financial_terms={"currency": "NGN"},
    )
    mock_store = SimpleNamespace(id=store_id, owner_id=seller_id)
    buyer_binding = SimpleNamespace(customer_id="1" * 24, profile_digest="d1")
    seller_binding = SimpleNamespace(customer_id="2" * 24, profile_digest="d2")

    mock_db = MagicMock()
    mock_db.get.return_value = mock_store

    cfg = SimpleNamespace(PAYLUK_STANDARD_MINIMUM_MINOR=100000)

    with (
        patch("api.infrastructure.payluk_checkout_service.orders.owned", return_value=mock_order),
        patch("api.infrastructure.payluk_checkout_service.binding", side_effect=[buyer_binding, seller_binding]),
    ):
        order, customers, digest = payluk_context(mock_db, buyer_id, order_id, cfg)

    assert order.id == order_id
    assert len(customers) == 2
    assert isinstance(digest, str) and len(digest) == 64


def test_book_schema_accepts_order_id():
    oid = uuid4()
    cmd = Book(
        client_id=uuid4(),
        acknowledged=True,
        option_id=uuid4(),
        expected_wallet_debit_minor=250000,
        order_id=oid,
    )
    assert cmd.order_id == oid


if __name__ == "__main__":
    test_create_standard_includes_additional_fee()
    test_payluk_context_allows_delivery_fee()
    test_book_schema_accepts_order_id()
    print("ALL 3 SHIPBUBBLE ORDER BRIDGE TESTS PASSED")

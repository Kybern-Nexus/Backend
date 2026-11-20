import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from api.infrastructure.payluk_api import CanonicalRecord, PaylukAPIUnavailable
from api.infrastructure.payluk_release import PaylukReleaseAdapter
from api.modules.commerce.release_orchestration import ADAPTERS, Submission


def test_payluk_release_adapter_registered():
    assert "payluk" in ADAPTERS
    assert ADAPTERS["payluk"].provider == "payluk"


def test_payluk_release_adapter_submit_success():
    adapter_mock = AsyncMock()
    adapter_mock.confirm_delivery.return_value = CanonicalRecord(
        {"id": "c" * 24, "status": "COMPLETED", "state": "CLOSED"}
    )
    rel_adapter = PaylukReleaseAdapter(adapter=adapter_mock)

    item_id = uuid4()
    order_id = uuid4()
    attempt_id = uuid4()
    binding_id = uuid4()

    mock_item = SimpleNamespace(id=item_id, order_id=order_id)
    mock_attempt = SimpleNamespace(id=attempt_id, order_id=order_id, provider="payluk", state="confirmed")
    mock_binding = SimpleNamespace(
        attempt_id=attempt_id,
        escrow_id="e" * 24,
        buyer_binding_id=binding_id,
    )
    mock_buyer = SimpleNamespace(id=binding_id, customer_id="b" * 24)

    mock_db = MagicMock()
    def get_mock(model, ident):
        from api.modules.commerce.ledger_models import LedgerItem
        from api.infrastructure.payluk_order_models import PaylukOrderBinding
        from api.infrastructure.payluk_models import PaylukCustomerBinding
        if model is LedgerItem and ident == item_id:
            return mock_item
        if model is PaylukOrderBinding and ident == attempt_id:
            return mock_binding
        if model is PaylukCustomerBinding and ident == binding_id:
            return mock_buyer
        return None

    mock_db.get.side_effect = get_mock
    mock_db.scalar.return_value = mock_attempt

    mock_session_factory = MagicMock()
    mock_session_factory.return_value.__enter__.return_value = mock_db

    sub = Submission(
        provider="payluk",
        reference="REL-123456",
        item_id=item_id,
        coverage_version=uuid4(),
        cumulative_quantity="1",
        amount_minor=100000,
    )

    with patch("api.infrastructure.payluk_release.SessionLocal", mock_session_factory):
        res = asyncio.run(rel_adapter.submit(sub))

    assert res["outcome"] == "approved"
    assert res["reference"] == "REL-123456"
    assert res["event_id"] == f"payluk:release:{'e' * 24}"
    assert res["approval"] is not None
    assert res["approval"].provider == "payluk"
    assert res["approval"].amount_minor == 100000
    adapter_mock.confirm_delivery.assert_awaited_once_with("e" * 24, buyer_id="b" * 24)


def test_payluk_release_adapter_submit_unavailable_returns_pending():
    adapter_mock = AsyncMock()
    adapter_mock.confirm_delivery.side_effect = PaylukAPIUnavailable(retry_after=60)
    rel_adapter = PaylukReleaseAdapter(adapter=adapter_mock)

    item_id = uuid4()
    order_id = uuid4()
    attempt_id = uuid4()
    binding_id = uuid4()

    mock_item = SimpleNamespace(id=item_id, order_id=order_id)
    mock_attempt = SimpleNamespace(id=attempt_id, order_id=order_id, provider="payluk", state="confirmed")
    mock_binding = SimpleNamespace(
        attempt_id=attempt_id,
        escrow_id="e" * 24,
        buyer_binding_id=binding_id,
    )
    mock_buyer = SimpleNamespace(id=binding_id, customer_id="b" * 24)

    mock_db = MagicMock()
    def get_mock(model, ident):
        from api.modules.commerce.ledger_models import LedgerItem
        from api.infrastructure.payluk_order_models import PaylukOrderBinding
        from api.infrastructure.payluk_models import PaylukCustomerBinding
        if model is LedgerItem and ident == item_id:
            return mock_item
        if model is PaylukOrderBinding and ident == attempt_id:
            return mock_binding
        if model is PaylukCustomerBinding and ident == binding_id:
            return mock_buyer
        return None

    mock_db.get.side_effect = get_mock
    mock_db.scalar.return_value = mock_attempt

    mock_session_factory = MagicMock()
    mock_session_factory.return_value.__enter__.return_value = mock_db

    sub = Submission(
        provider="payluk",
        reference="REL-123456",
        item_id=item_id,
        coverage_version=uuid4(),
        cumulative_quantity="1",
        amount_minor=100000,
    )

    with patch("api.infrastructure.payluk_release.SessionLocal", mock_session_factory):
        res = asyncio.run(rel_adapter.submit(sub))

    assert res["outcome"] == "pending"
    assert res["reference"] == "REL-123456"

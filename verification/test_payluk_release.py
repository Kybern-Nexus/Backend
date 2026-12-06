"""A delivery acknowledgement is not seller cash or a partial release authority."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from api.infrastructure.payluk_api import CanonicalRecord, PaylukAPIUnavailable
from api.infrastructure.payluk_release import PaylukReleaseAdapter, ReleaseContext
from api.modules.commerce.release_orchestration import ADAPTERS, Submission
from verification.test_payluk_seller_settlement import sample


@pytest.fixture
def release_case():
    terms, escrow, credit, now = sample()
    credit.update(fee=0, createdAt=now.isoformat())
    request = Submission("payluk", "REL-synthetic", uuid4(), uuid4(), "1", 980000)
    context = ReleaseContext(request, terms.expected, Decimal(1), 980000, Decimal(1))
    api = AsyncMock()
    api.confirm_delivery.return_value = CanonicalRecord(
        {"status": "COMPLETED", "state": "CLOSED"}
    )
    api.escrow.return_value = CanonicalRecord(escrow)
    api.escrow_credit.return_value = CanonicalRecord(credit)
    adapter = PaylukReleaseAdapter(
        SimpleNamespace(PAYLUK_VERIFICATION_TIMEOUT_SECONDS=1), adapter=api
    )
    with patch.object(adapter, "_context", return_value=context):
        yield adapter, api, context, escrow, credit, now


def test_payluk_release_adapter_registered():
    assert ADAPTERS["payluk"].provider == "payluk"


@pytest.mark.parametrize("action", ["submit", "lookup"])
def test_exact_completed_escrow_and_seller_credit_approve(release_case, action):
    adapter, api, context, _, credit, now = release_case
    result = asyncio.run(
        adapter.submit(context.request, now=now)
        if action == "submit"
        else adapter.lookup(context.request.reference, now=now)
    )
    assert result["outcome"] == "approved"
    assert result["approval"].amount_minor == 980000
    assert result["approval"].operation_id == f"payluk:credit:{credit['id']}"
    assert api.confirm_delivery.await_count == (1 if action == "submit" else 0)
    api.escrow.assert_awaited_once_with(
        context.expected.token, customer_id=context.expected.seller_id
    )
    api.escrow_credit.assert_awaited_once_with(
        context.expected.token,
        customer_id=context.expected.seller_id,
        created_at=context.expected.created_at,
    )


@pytest.mark.parametrize("action", ["submit", "lookup"])
@pytest.mark.parametrize(
    "change",
    [
        {"amount": 10000},
        {"fee": 999},
        {"customerId": "b" * 24},
        {"currency": "USD"},
        {"environment": "live"},
        {"merchantId": 43},
        {"id": "invalid"},
        {"status": "pending"},
        {"status": "reversed"},
        {"creditType": "debit"},
        {"transactionType": "commission"},
        {"escrowDetails": {"paymentToken": "PY_otherstore"}},
        {"createdAt": None},
        {"createdAt": "2020-01-01T00:00:00Z"},
    ],
)
def test_acknowledgement_cannot_replace_matching_seller_cash(
    release_case, action, change
):
    adapter, _, context, _, credit, now = release_case
    credit.update(change)
    result = asyncio.run(
        adapter.submit(context.request, now=now)
        if action == "submit"
        else adapter.lookup(context.request.reference, now=now)
    )
    assert result["outcome"] == "pending" and result["approval"] is None


@pytest.mark.parametrize(
    "state,status",
    [
        ("CLOSED", "REFUNDED"),
        ("CLOSED", "SPLIT"),
        ("CLOSED", "CLAIMED"),
        ("OPENED", "COMPLETED"),
        ("OPENED", "ONGOING"),
    ],
)
def test_closed_or_claimed_escrow_alone_is_not_completion(release_case, state, status):
    adapter, _, context, escrow, _, now = release_case
    escrow.update(state=state, status=status)
    result = asyncio.run(adapter.lookup(context.request.reference, now=now))
    assert result["outcome"] == "pending" and result["approval"] is None


@pytest.mark.parametrize("method", ["confirm_delivery", "escrow", "escrow_credit"])
def test_unavailable_evidence_retains_pending_without_fabricated_credit(
    release_case, method
):
    adapter, api, context, _, _, now = release_case
    getattr(api, method).side_effect = PaylukAPIUnavailable()
    result = asyncio.run(adapter.submit(context.request, now=now))
    assert result["outcome"] == "pending" and result["approval"] is None


def test_partial_quantity_never_submits_whole_escrow_confirmation(release_case):
    adapter, api, context, _, _, now = release_case
    partial = replace(
        context,
        request=replace(
            context.request, cumulative_quantity="0.5", amount_minor=490000
        ),
    )
    with patch.object(adapter, "_context", return_value=partial):
        result = asyncio.run(adapter.submit(partial.request, now=now))
    assert result["outcome"] == "pending"
    api.confirm_delivery.assert_not_awaited()


def test_changed_seller_fee_basis_blocks_before_provider_release(release_case):
    adapter, api, context, _, _, now = release_case
    changed = replace(
        context, expected=replace(context.expected, seller_fee_minor=70000)
    )
    with patch.object(adapter, "_context", return_value=changed):
        result = asyncio.run(adapter.submit(changed.request, now=now))
    assert result["outcome"] == "pending" and result["approval"] is None
    api.confirm_delivery.assert_not_awaited()


def test_replayed_credit_has_stable_financial_identity_and_observation_time(
    release_case,
):
    adapter, _, context, _, _, now = release_case
    first = asyncio.run(adapter.lookup(context.request.reference, now=now))
    second = asyncio.run(
        adapter.lookup(context.request.reference, now=now + timedelta(seconds=5))
    )
    assert first == second


def test_separate_pending_reads_do_not_reuse_an_event_with_changed_facts(release_case):
    adapter, api, context, _, _, now = release_case
    api.escrow.side_effect = PaylukAPIUnavailable()
    first = asyncio.run(adapter.lookup(context.request.reference, now=now))
    second = asyncio.run(
        adapter.lookup(context.request.reference, now=now + timedelta(seconds=5))
    )
    assert first["outcome"] == second["outcome"] == "pending"
    assert first["event_id"] != second["event_id"]


def test_context_uses_persisted_item_and_sealed_original_binding():
    terms, _, _, _ = sample()
    item_id, order_id, attempt_id, coverage = uuid4(), uuid4(), uuid4(), uuid4()
    intent = SimpleNamespace(
        provider="payluk",
        submitted_at=terms.assessed_at,
        item_id=item_id,
        order_id=order_id,
        coverage_version=coverage,
        cumulative_quantity=Decimal(1),
        amount_minor=980000,
    )
    item = SimpleNamespace(
        id=item_id,
        order_id=order_id,
        attempt_id=attempt_id,
        quantity=Decimal(1),
        seller_net_minor=980000,
    )
    order = SimpleNamespace(id=order_id, buyer_id=uuid4())
    factory = MagicMock()
    db = factory.return_value.__enter__.return_value
    db.scalar.return_value = intent
    db.get.side_effect = [item, order]
    db.scalars.return_value = [item_id]
    adapter = PaylukReleaseAdapter(session_factory=factory)
    with patch(
        "api.infrastructure.payluk_release.historical_expected",
        return_value=terms.expected,
    ) as load, patch(
        "api.infrastructure.payluk_release.receipts.confirmed", return_value=Decimal(1)
    ) as confirmed:
        context = adapter._context("REL-synthetic")
    assert context.buyer_confirmed_quantity == Decimal(1)
    confirmed.assert_called_once_with(db, item_id)
    assert context.expected == terms.expected
    load.assert_called_once_with(db, order.buyer_id, attempt_id, config=adapter.config)
    # Independently refundable lines must not be released by a whole-escrow call.
    db.get.side_effect = [item, order]
    db.scalars.return_value = [item_id, uuid4()]
    with pytest.raises(ValueError):
        adapter._context("REL-synthetic")


@pytest.mark.parametrize("quantity", [Decimal(0), Decimal("0.5"), Decimal("1.5")])
def test_silence_or_incomplete_receipt_cannot_confirm_as_the_buyer(release_case, quantity):
    adapter, api, context, _, _, now = release_case
    missing_consent = replace(context, buyer_confirmed_quantity=quantity)
    with patch.object(adapter, "_context", return_value=missing_consent):
        result = asyncio.run(adapter.submit(context.request, now=now))
    assert result["outcome"] == "pending" and result["approval"] is None
    api.confirm_delivery.assert_not_awaited()
    api.claim_funds.assert_not_awaited()
    api.escrow.assert_not_awaited()
    api.escrow_credit.assert_not_awaited()


def test_recovery_can_read_actual_seller_cash_without_replaying_buyer_consent(release_case):
    adapter, api, context, _, _, now = release_case
    with patch.object(adapter, "_context", return_value=replace(context, buyer_confirmed_quantity=Decimal(0))):
        result = asyncio.run(adapter.lookup(context.request.reference, now=now))
    assert result["outcome"] == "approved"
    api.confirm_delivery.assert_not_awaited()
    api.claim_funds.assert_not_awaited()

"""Exact seller cash evidence is distinct from commission/custody acceptance."""

from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from api.infrastructure.payluk_capture import CaptureNeedsReview, ExpectedCapture
from api.infrastructure.payluk_seller_settlement import (
    SellerSettlementTerms,
    verify_uncommissioned_credit,
)


def sample():
    now = datetime(2026, 11, 18, 12, tzinfo=timezone.utc)
    expected = ExpectedCapture(
        "a" * 24,
        "PY_synthetic",
        "b" * 24,
        "c" * 24,
        "mp-" + "0" * 32,
        1000000,
        0,
        20000,
        now - timedelta(days=1),
        42,
    )
    terms = SellerSettlementTerms(
        "MP-SYNTHETIC",
        uuid4(),
        uuid4(),
        None,
        expected,
        "1" * 64,
        "2" * 64,
        now,
        "1",
        "1",
        1000000,
        0,
        980000,
        20000,
        (),
        ("provider_fee_composition",),
        "3" * 64,
    )
    escrow = {
        "id": "a" * 24,
        "paymentToken": "PY_synthetic",
        "isSeller": True,
        "whoPays": "seller",
        "settlementType": "STANDARD",
        "totalQuantity": 1,
        "status": "COMPLETED",
        "state": "CLOSED",
        "amount": 10000,
        "fee": 200,
        "additionalFee": 0,
        "paidAt": str(int((now - timedelta(hours=1)).timestamp())),
    }
    credit = {
        "id": "d" * 24,
        "transactionType": "escrow",
        "creditType": "credit",
        "status": "success",
        "currency": "NGN",
        "amount": 9800,
        "fee": 200,
        "customerId": "c" * 24,
        "escrowDetails": {"paymentToken": "PY_synthetic"},
    }
    return terms, escrow, credit, now


def test_exact_net_seller_credit_is_evidence_not_release_or_bank_authority():
    terms, escrow, credit, now = sample()
    result = verify_uncommissioned_credit(terms, escrow, credit, now=now)
    assert result.amount_minor == 980000 and result.charge_id == "d" * 24
    assert not hasattr(result, "approval") and not hasattr(result, "coverage_version")
    with pytest.raises(FrozenInstanceError):
        result.amount_minor = 1000000
    report = terms.report()
    assert (
        not report["release_submission_enabled"] and not report["commission_collected"]
    )
    assert (
        not report["bank_payment_confirmed"]
        and not report["provider_fee_composition_accepted"]
    )
    assert "b" * 24 not in repr(result) and str(terms.item_id) not in str(report)


@pytest.mark.parametrize(
    "changes",
    [
        {"amount": 10000},
        {"amount": 9800.0},
        {"fee": 0},
        {"currency": "USD"},
        {"creditType": "debit"},
        {"status": "pending"},
        {"status": "reversed"},
        {"customerId": "b" * 24},
        {"transactionType": "commission"},
        {"merchantId": 43},
        {"environment": "production"},
        {"escrowDetails": {"paymentToken": "PY_otherstore"}},
        {"id": "invalid"},
    ],
)
def test_wrong_gross_identity_currency_or_nonfinal_credit_is_rejected(changes):
    terms, escrow, credit, now = sample()
    credit.update(changes)
    with pytest.raises(CaptureNeedsReview):
        verify_uncommissioned_credit(terms, escrow, credit, now=now)


@pytest.mark.parametrize(
    "changes",
    [
        {"local_blockers": ("buyer_refund_obligation",)},
        {"commission_minor": 30000},
        {"releasable_quantity": "0.5"},
        {"assessed_at": datetime(2026, 11, 17, 12, tzinfo=timezone.utc)},
    ],
)
def test_unknown_commission_incomplete_scope_or_stale_terms_never_certify_settlement(
    changes,
):
    terms, escrow, credit, now = sample()
    terms = replace(terms, **changes)
    with pytest.raises(CaptureNeedsReview):
        verify_uncommissioned_credit(terms, escrow, credit, now=now)


def test_delivery_cannot_be_included_in_seller_cash_or_assumed_paid_to_carrier():
    terms, escrow, credit, now = sample()
    terms = replace(terms, expected=replace(terms.expected, delivery_minor=100000))
    escrow["additionalFee"] = 1000
    with pytest.raises(CaptureNeedsReview):
        verify_uncommissioned_credit(terms, escrow, credit, now=now)


def test_seller_claim_is_not_buyer_confirmed_completion():
    terms, escrow, credit, now = sample()
    escrow["status"] = "CLAIMED"
    with pytest.raises(CaptureNeedsReview):
        verify_uncommissioned_credit(terms, escrow, credit, now=now)

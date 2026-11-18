"""Persisted private estimates, atomic reviews and immutable financial provenance."""

from datetime import timedelta
import json
from uuid import UUID
import pytest
from sqlalchemy import select, update, delete, func
from sqlalchemy.exc import DBAPIError
from verification.test_marketplace_cart import (
    buyer_cart as buyer_cart,
    chat as chat,
    catalog as catalog,
    identity as identity,
    work as work,
    body,
    checkout_body,
)  # noqa: F401
from api.modules.commerce import checkout, service, financials, benefits
from api.modules.commerce.models import CheckoutReview
from api.modules.commerce.financial_models import CheckoutFinancialTerms
from api.modules.commerce.benefit_models import MerchantActivation, WaitlistEntry
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.infrastructure.jobs.models import utcnow

pytestmark = pytest.mark.integration


@pytest.fixture
def financial(request):
    scope, _ = request.getfixturevalue("buyer_cart")
    with scope[0].begin() as db:
        saved = service.put_item(db, scope[2], body(scope))
    return scope, saved


def test_financial_estimates_are_private_unknown_fees_stay_unknown_and_replay_once(
    financial,
):
    scope, saved = financial
    command = checkout_body(saved, scope[3])
    with scope[0].begin() as db:
        review = checkout.prepare(db, scope[2], command)
        row = db.get(CheckoutFinancialTerms, UUID(review["id"]))
        assert row.terms["authority"] == "review_only"
        assert row.terms["commission_basis_points_estimate"] == 500
        for key in [
            "provider_charges_minor",
            "taxes_minor",
            "seller_net_minor",
            "payable_total_minor",
            "commission_locked_at",
        ]:
            assert row.terms[key] is None
        assert row.terms["payment_ready"] is False
        item = row.terms["items"][0]
        assert (
            item["commission_estimate_minor"]
            == (item["commission_basis_minor"] * 5 + 50) // 100
        )
        assert "commission_estimate_minor" not in json.dumps(review, default=str)
        assert "benefit_status_at_review" not in json.dumps(review, default=str)
        assert len(row.review_digest) == 64
        before = row.terms
    with scope[0].begin() as db:
        assert checkout.prepare(db, scope[2], command) == review
        assert (
            db.scalar(
                select(func.count())
                .select_from(CheckoutFinancialTerms)
                .where(CheckoutFinancialTerms.review_id == UUID(review["id"]))
            )
            == 1
        )
        assert db.get(CheckoutFinancialTerms, UUID(review["id"])).terms == before


def test_unknown_history_never_becomes_a_zero_or_standard_fee_guess(financial):
    scope, saved = financial
    with scope[0].begin() as db:
        db.add(MerchantActivation(merchant_id=scope[1], historical_unknown=True))
        db.flush()
        review = checkout.prepare(db, scope[2], checkout_body(saved, scope[3]))
        terms = db.get(CheckoutFinancialTerms, UUID(review["id"])).terms
        assert terms["commission_basis_points_estimate"] is None
        assert terms["items"][0]["commission_estimate_minor"] is None
        assert terms["benefit_status_at_review"] == "activation_history_requires_review"


def test_waiver_estimate_is_frozen_but_not_a_payment_time_lock(financial):
    scope, saved = financial
    key = None
    try:
        with scope[0].begin() as db:
            user = db.get(User, scope[1])
            user.email = user.email.replace("@example.test", "@example.com")
            entry = benefits.record_waitlist_entry(
                db,
                email=user.email,
                joined_at=utcnow() - timedelta(days=1),
                source_ref="synthetic financial review",
            )
            key = entry.email_digest
            benefits.record_first_activation(db, db.get(Store, scope[3]))
            review = checkout.prepare(db, scope[2], checkout_body(saved, scope[3]))
            terms = db.get(CheckoutFinancialTerms, UUID(review["id"])).terms
            assert terms["commission_basis_points_estimate"] == 0
            assert terms["commission_locked_at"] is None
            assert terms["benefit_expires_at"] is not None
        with scope[0].begin() as db:
            assert not benefits.merchant_status(
                db, scope[1], at=utcnow() + timedelta(days=31)
            )["waiver_active"]
            assert db.get(CheckoutFinancialTerms, UUID(review["id"])).terms == terms
    finally:
        if key:
            with scope[0].begin() as db:
                db.execute(
                    delete(MerchantActivation).where(
                        MerchantActivation.merchant_id == scope[1]
                    )
                )
                db.execute(
                    delete(WaitlistEntry).where(WaitlistEntry.email_digest == key)
                )


def test_financial_terms_block_direct_update_delete_but_follow_parent_cleanup(
    financial,
):
    scope, saved = financial
    with scope[0].begin() as db:
        review = checkout.prepare(db, scope[2], checkout_body(saved, scope[3]))
        ident = UUID(review["id"])
        for operation in [
            update(CheckoutFinancialTerms)
            .where(CheckoutFinancialTerms.review_id == ident)
            .values(terms={}),
            delete(CheckoutFinancialTerms).where(
                CheckoutFinancialTerms.review_id == ident
            ),
        ]:
            with pytest.raises(DBAPIError):
                with db.begin_nested():
                    db.execute(operation)
        db.execute(delete(CheckoutReview).where(CheckoutReview.id == ident))
        assert db.get(CheckoutFinancialTerms, ident) is None


def test_failed_financial_capture_rolls_back_review_and_leaves_cart(
    financial, monkeypatch
):
    scope, saved = financial
    command = checkout_body(saved, scope[3])

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic capture failure")

    monkeypatch.setattr(financials, "capture", fail)
    with pytest.raises(RuntimeError):
        with scope[0].begin() as db:
            checkout.prepare(db, scope[2], command)
    with scope[0]() as db:
        assert (
            db.scalar(
                select(CheckoutReview).where(
                    CheckoutReview.buyer_id == scope[2],
                    CheckoutReview.client_id == command.client_id,
                )
            )
            is None
        )
        assert service.view(db, scope[2]) == saved

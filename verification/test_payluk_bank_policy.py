"""Approved launch policy: resolved bank eligibility never fabricates identity KYC."""

# ruff: noqa: F401, F811
import importlib
from datetime import timedelta
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from api.infrastructure import payluk_seller_bank as banks
from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import payouts
from api.modules.commerce.payout_models import EligibilityAttestation, PayoutRequest
from api.v1.app.user.models.user_model import User
from verification.test_payluk_payout_quotes import (
    base_buyer_cart,
    buyer_cart,
    capture,
    case,
    catalog,
    chat,
    identity,
    prepared,
    quote_scope,
    scenario,
    work,
)

pytestmark = pytest.mark.integration


def test_bank_policy_allows_launch_payouts_without_identity_or_business_badges(
    quote_scope,
):
    s = quote_scope
    with s.factory.begin() as db:
        result = banks.status(db, db.get(User, s.ctx[1]), s.cfg)
        assert result["withdrawals_enabled"] and result["bank"]["bank_verified"]
        assert result["identity_verification_required"] is False
        assert (
            result["identity_verified"] is False
            and result["bank"]["kyc_approved"] is False
        )
        assert result["business_verification_required"] is False
        fact = payouts.eligibility(db, s.ctx[3], "payluk", f"payluk:bank:{s.bank_id}")
        assert fact.facts["eligibility_policy"] == "payluk_bank_resolution_v1"
        assert fact.facts["kyc_verified"] is False
        # Replaying a status read does not invent a new attestation each time.
        again = banks.status(db, db.get(User, s.ctx[1]), s.cfg)
        assert again["withdrawals_enabled"]
        assert (
            len(
                list(
                    db.scalars(
                        select(EligibilityAttestation).where(
                            EligibilityAttestation.store_id == s.ctx[3]
                        )
                    )
                )
            )
            == 1
        )


def test_legacy_bank_derived_kyc_is_preserved_but_not_reused(quote_scope):
    s = quote_scope
    with s.factory.begin() as db:
        old = payouts.attest(
            db,
            payouts.TrustedEligibility(
                store_id=s.ctx[3],
                provider="payluk",
                beneficiary_token=f"payluk:bank:{s.bank_id}",
                event_id=f"payluk:seller-bank:{s.bank_id}",
                observed_at=utcnow() - timedelta(minutes=1),
                expires_at=utcnow() + timedelta(minutes=30),
                kyc_verified=True,
                bank_verified=True,
            ),
        )
        assert (
            payouts.eligibility(db, s.ctx[3], "payluk", f"payluk:bank:{s.bank_id}")
            is None
        )
        assert banks.status(db, db.get(User, s.ctx[1]), s.cfg)["withdrawals_enabled"]
        current = payouts.eligibility(
            db, s.ctx[3], "payluk", f"payluk:bank:{s.bank_id}"
        )
        assert current.id != old.id and current.facts["kyc_verified"] is False
        assert old.facts["kyc_verified"] is True
        # The SQL guard independently rejects inserting a new payout under legacy facts.
        with pytest.raises(DBAPIError), db.begin_nested():
            db.add(
                PayoutRequest(
                    id=uuid4(),
                    store_id=s.ctx[3],
                    client_id=uuid4(),
                    provider="payluk",
                    reference="mpo-" + uuid4().hex,
                    beneficiary_token=old.beneficiary_token,
                    eligibility_id=old.id,
                    fingerprint="f" * 64,
                    quote={},
                    amount_minor=100000,
                    fee_minor=0,
                    bank_net_minor=100000,
                    currency="NGN",
                    state="requested",
                    created_at=utcnow(),
                    reconciliation_required=False,
                )
            )
            db.flush()


def test_bank_confirmation_cannot_clear_payout_revocation(quote_scope):
    s = quote_scope
    with s.factory.begin() as db:
        payouts.attest(
            db,
            payouts.TrustedEligibility(
                store_id=s.ctx[3],
                provider="payluk",
                beneficiary_token=f"payluk:bank:{s.bank_id}",
                event_id="synthetic-account-hold",
                observed_at=utcnow(),
                expires_at=utcnow() + timedelta(minutes=30),
                kyc_verified=False,
                bank_verified=True,
                revoked=True,
                eligibility_policy="payluk_bank_resolution_v1",
            ),
        )
        result = banks.status(db, db.get(User, s.ctx[1]), s.cfg)
        assert result["bank"]["bank_verified"] and not result["withdrawals_enabled"]
        assert result["status"] == "review_required"


@pytest.mark.parametrize("provider,kyc", [("other_provider", False), ("payluk", True)])
def test_bank_policy_cannot_waive_another_provider_or_claim_kyc(
    quote_scope, provider, kyc
):
    s = quote_scope
    with pytest.raises(ValidationError):
        payouts.TrustedEligibility(
            store_id=s.ctx[3],
            provider=provider,
            beneficiary_token=f"payluk:bank:{s.bank_id}",
            event_id="synthetic-policy",
            observed_at=utcnow(),
            expires_at=utcnow() + timedelta(minutes=1),
            kyc_verified=kyc,
            bank_verified=True,
            eligibility_policy="payluk_bank_resolution_v1",
        )


def test_policy_downgrade_refuses_new_attestation_history(quote_scope):
    s = quote_scope
    migration = importlib.import_module(
        "api.v1.database.migrations.versions.t03i20261124b_payluk_bank_policy"
    )
    with s.factory.begin() as db:
        banks.status(db, db.get(User, s.ctx[1]), s.cfg)
        with (
            pytest.raises(DBAPIError),
            db.begin_nested(),
            Operations.context(MigrationContext.configure(db.connection())),
        ):
            migration.downgrade()


def test_parallel_bank_status_uses_one_policy_assessment(quote_scope):
    from concurrent.futures import ThreadPoolExecutor

    s = quote_scope

    def assess():
        with s.factory.begin() as db:
            return banks.status(db, db.get(User, s.ctx[1]), s.cfg)[
                "withdrawals_enabled"
            ]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert all(pool.map(lambda _: assess(), range(2)))
    with s.factory() as db:
        facts = list(
            db.scalars(
                select(EligibilityAttestation).where(
                    EligibilityAttestation.store_id == s.ctx[3]
                )
            )
        )
        assert len(facts) == 1 and facts[0].facts["kyc_verified"] is False

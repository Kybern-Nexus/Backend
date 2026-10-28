"""Internal partner payout facts conserve real item proceeds and never invent a bank result."""

# Shared fixture imports register the isolated commerce dependencies.
# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.exc import DBAPIError

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.precision import MAX_MONEY
from api.modules.commerce import ledger, payouts
from api.modules.commerce.ledger_models import LedgerEntry, LedgerJournal
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.payout_models import (
    EligibilityAttestation,
    PayoutAllocation,
    PayoutConflict,
    PayoutReceipt,
    PayoutRequest,
)
from api.v1.app.user.models.user_model import User
from verification.test_commerce_ledger import (
    buyer_cart,
    catalog,
    chat,
    funded,
    identity,
    prepared,
    scenario,
    work,
)
from verification.test_commerce_ledger import (
    observe as observe_payment,
)

pytestmark = pytest.mark.integration
BENEFICIARY = "synthetic-beneficiary-token"


@pytest.fixture
def payout_scope(request):
    funded_scope = request.getfixturevalue("funded")
    ctx, order, attempt_id, observation, item_id = funded_scope
    with ctx[0]() as db:
        amount = ledger.item_balances(db, item_id)["seller_held"]
        provider = db.get(PaymentAttempt, attempt_id).provider
    # This is isolated trusted test setup, never a public receipt/release bypass.
    return SimpleNamespace(
        ctx=ctx,
        order_id=UUID(order["id"]),
        attempt_id=attempt_id,
        observation=observation,
        item_id=item_id,
        total=amount,
        provider=provider,
        now=utcnow(),
    )


def classify(scope, amount, source, target, authority):
    with scope.ctx[0].begin() as db:
        ledger.transfer(
            db,
            scope.ctx[3],
            scope.item_id,
            ledger.ProceedsTransfer(
                operation_id=uuid4(),
                authority_id="synthetic-test-authority-" + str(uuid4()),
                authority_kind=authority,
                source=source,
                target=target,
                amount_minor=amount,
            ),
            now=scope.now,
        )


@pytest.fixture
def available_scope(payout_scope):
    scope = payout_scope
    classify(scope, scope.total, "seller_held", "seller_available", "receipt_confirmed")
    return scope


def attestation(scope, **changes):
    return payouts.TrustedEligibility(
        **(
            {
                "store_id": scope.ctx[3],
                "provider": scope.provider,
                "beneficiary_token": BENEFICIARY,
                "event_id": str(uuid4()),
                "observed_at": scope.now,
                "expires_at": scope.now + timedelta(hours=1),
                "kyc_verified": True,
                "bank_verified": True,
            }
            | changes
        )
    )


def attest(scope, fact=None, *, now=None):
    fact = fact or attestation(scope)
    with scope.ctx[0].begin() as db:
        return payouts.attest(db, fact, now=now or scope.now).id


@pytest.fixture
def eligible_scope(available_scope):
    scope = available_scope
    attest(scope)
    return scope


def quote(scope, amount=10000, **changes):
    return payouts.TrustedPayoutQuote(
        **(
            {
                "store_id": scope.ctx[3],
                "provider": scope.provider,
                "beneficiary_token": BENEFICIARY,
                "quote_id": str(uuid4()),
                "amount_minor": amount,
                "fee_minor": 100,
                "bank_net_minor": amount - 100,
                "min_amount_minor": 1,
                "max_amount_minor": MAX_MONEY,
                "currency": "NGN",
                "issued_at": scope.now,
                "expires_at": scope.now + timedelta(minutes=10),
            }
            | changes
        )
    )


def reserve(scope, value=None, confirmed_quote=None):
    value = value or payouts.Request(client_id=uuid4(), amount_minor=10000)
    confirmed_quote = confirmed_quote or quote(scope, value.amount_minor)
    with scope.ctx[0].begin() as db:
        return payouts.request(
            db, db.get(User, scope.ctx[1]), value, confirmed_quote, now=scope.now
        )


def claim(scope, payout_id, *, now=None):
    with scope.ctx[0].begin() as db:
        return payouts.claim_submission(
            db, UUID(str(payout_id)), now=now or scope.now + timedelta(seconds=1)
        )


def observation(scope, request, outcome="succeeded", **changes):
    return payouts.TrustedPayoutObservation(
        **(
            {
                "provider": scope.provider,
                "reference": request["reference"],
                "event_id": str(uuid4()),
                "operation_id": "synthetic-operation-" + request["id"],
                "outcome": outcome,
                "returned_minor": request["amount_minor"]
                if outcome in {"failed", "reversed"}
                else None,
                "amount_minor": request["amount_minor"],
                "fee_minor": request["fee_minor"],
                "bank_net_minor": request["bank_net_minor"],
                "currency": "NGN",
                "beneficiary_token": BENEFICIARY,
                "observed_at": scope.now + timedelta(seconds=2),
            }
            | changes
        )
    )


def observe(scope, fact):
    with scope.ctx[0].begin() as db:
        return payouts.observe(db, fact, now=scope.now + timedelta(minutes=1))


def balances(scope):
    with scope.ctx[0]() as db:
        return ledger.item_balances(db, scope.item_id)


def assert_balanced(scope):
    with scope.ctx[0]() as db:
        journals = list(
            db.scalars(
                select(LedgerJournal).where(LedgerJournal.order_id == scope.order_id)
            )
        )
        for journal in journals:
            entries = list(
                db.scalars(
                    select(LedgerEntry).where(LedgerEntry.journal_id == journal.id)
                )
            )
            assert journal.sealed and len(entries) == journal.entry_count
            assert sum(entry.amount_minor for entry in entries) == 0
            assert (
                sum(entry.amount_minor for entry in entries if entry.amount_minor > 0)
                == journal.amount_minor
            )
        assert all(
            value >= 0 for value in ledger.item_balances(db, scope.item_id).values()
        )


def test_partial_payout_reserves_exact_gross_fee_and_bank_net_with_private_binding(
    eligible_scope,
):
    scope = eligible_scope
    result = reserve(scope)
    assert result["state"] == "requested"
    assert (
        result["amount_minor"]
        == result["fee_minor"] + result["bank_net_minor"]
        == 10000
    )
    assert not result["withdrawals_enabled"] and not result["custody_provider_verified"]
    assert "beneficiary_token" not in result and BENEFICIARY not in str(result)
    held = balances(scope)
    assert (
        held["seller_available"] == scope.total - 10000
        and held["seller_processing"] == 10000
    )
    with scope.ctx[0]() as db:
        allocation = db.get(PayoutAllocation, (UUID(result["id"]), scope.item_id))
        assert allocation.amount_minor == 10000
        bound = payouts.submission_context(db, UUID(result["id"]))
        assert bound["beneficiary_token"] == BENEFICIARY
        assert bound["reference"] == result["reference"]
        bound["amount_minor"] = 1
        assert (
            payouts.submission_context(db, UUID(result["id"]))["amount_minor"] == 10000
        )
    assert_balanced(scope)


def test_same_client_replay_is_once_but_changed_request_or_quote_is_rejected(
    eligible_scope,
):
    scope = eligible_scope
    command = payouts.Request(client_id=uuid4(), amount_minor=10000)
    confirmed_quote = quote(scope)
    first = reserve(scope, command, confirmed_quote)
    assert reserve(scope, command, confirmed_quote) == first
    with pytest.raises(HTTPException):
        reserve(
            scope,
            command.model_copy(update={"amount_minor": 10001}),
            quote(scope, 10001),
        )
    with pytest.raises(HTTPException):
        reserve(
            scope, command, confirmed_quote.model_copy(update={"quote_id": "changed"})
        )
    with scope.ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(PayoutRequest)
                .where(PayoutRequest.store_id == scope.ctx[3])
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(PayoutAllocation)
                .where(PayoutAllocation.payout_id == UUID(first["id"]))
            )
            == 1
        )
    assert balances(scope)["seller_processing"] == 10000


def test_concurrent_different_partial_requests_cannot_overspend_available_proceeds(
    eligible_scope,
):
    scope = eligible_scope
    amount = scope.total * 3 // 4

    def attempt(_):
        try:
            return reserve(
                scope,
                payouts.Request(client_id=uuid4(), amount_minor=amount),
                quote(scope, amount),
            )["state"]
        except HTTPException as error:
            assert error.status_code == 409
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == ["rejected", "requested"]
    state = balances(scope)
    assert (
        state["seller_processing"] == amount
        and state["seller_available"] == scope.total - amount
    )
    assert_balanced(scope)


def test_missing_kyc_or_bank_eligibility_never_reserves_available_money(
    available_scope,
):
    scope = available_scope
    before = balances(scope)
    with pytest.raises(HTTPException):
        reserve(scope)
    assert balances(scope) == before


@pytest.mark.parametrize(
    "changes",
    [
        {"kyc_verified": False},
        {"bank_verified": False},
        {"revoked": True},
        {"observed_at": -2, "expires_at": -1},
    ],
)
def test_incomplete_revoked_or_expired_verified_evidence_fails_closed(
    available_scope, changes
):
    scope = available_scope
    fields = dict(changes)
    for name in ["observed_at", "expires_at"]:
        if name in fields:
            fields[name] = scope.now + timedelta(days=fields[name])
    attest(scope, attestation(scope, **fields))
    with pytest.raises(HTTPException):
        reserve(scope)
    assert balances(scope)["seller_available"] == scope.total
    assert balances(scope)["seller_processing"] == 0


def test_eligibility_events_are_replay_safe_and_cannot_be_rewritten_or_backdated(
    available_scope,
):
    scope = available_scope
    fact = attestation(scope)
    first = attest(scope, fact)
    assert attest(scope, fact) == first
    with pytest.raises(HTTPException):
        attest(scope, fact.model_copy(update={"kyc_verified": False}))
    with pytest.raises(HTTPException):
        attest(
            scope,
            fact.model_copy(
                update={
                    "event_id": str(uuid4()),
                    "observed_at": scope.now - timedelta(seconds=1),
                }
            ),
        )
    with pytest.raises(HTTPException):
        attest(
            scope,
            fact.model_copy(
                update={
                    "event_id": str(uuid4()),
                    "observed_at": scope.now + timedelta(seconds=1),
                }
            ),
        )


@pytest.mark.parametrize(
    "field,value",
    [("kyc_verified", "true"), ("bank_verified", 1), ("revoked", "false")],
)
def test_eligibility_verification_flags_are_strict_booleans(
    available_scope, field, value
):
    with pytest.raises(ValidationError):
        attestation(available_scope, **{field: value})


@pytest.mark.parametrize("amount", [0, -1, True, 1.5, "100", MAX_MONEY + 1])
def test_payout_amount_requires_exact_positive_bounded_minor_units(amount):
    with pytest.raises(ValidationError):
        payouts.Request(client_id=uuid4(), amount_minor=amount)


@pytest.mark.parametrize(
    "changes",
    [
        {"fee_minor": -1},
        {"bank_net_minor": 0},
        {"bank_net_minor": 10000},
        {"min_amount_minor": 10001},
        {"max_amount_minor": 9999},
    ],
)
def test_fee_net_and_provider_minimum_maximum_are_exact(available_scope, changes):
    with pytest.raises(ValidationError):
        quote(available_scope, **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"beneficiary_token": "different-beneficiary-token"},
        {"provider": "other_provider"},
        {"store_id": uuid4()},
        {"expires_at": -1, "issued_at": -2},
    ],
)
def test_request_requires_current_quote_for_this_store_provider_and_verified_beneficiary(
    eligible_scope, changes
):
    scope = eligible_scope
    fields = dict(changes)
    for name in ["issued_at", "expires_at"]:
        if name in fields:
            fields[name] = scope.now + timedelta(minutes=fields[name])
    with pytest.raises(HTTPException):
        reserve(scope, confirmed_quote=quote(scope, **fields))
    assert balances(scope)["seller_processing"] == 0


def test_held_disputed_and_payment_recovery_money_cannot_be_reserved(payout_scope):
    scope = payout_scope
    attest(scope)
    with pytest.raises(HTTPException):
        reserve(scope)
    classify(scope, scope.total, "seller_held", "seller_available", "receipt_confirmed")
    classify(
        scope, scope.total, "seller_available", "seller_disputed", "dispute_opened"
    )
    with pytest.raises(HTTPException):
        reserve(scope)
    classify(
        scope, scope.total, "seller_disputed", "seller_available", "dispute_resolved"
    )
    extra = scope.observation.model_copy(
        update={
            "event_id": str(uuid4()),
            "charge_id": "payout-recovery-" + str(uuid4()),
        }
    )
    observe_payment(scope.ctx, extra)
    with pytest.raises(HTTPException):
        reserve(scope)
    assert balances(scope)["seller_processing"] == 0


@pytest.mark.parametrize("invalidated", ["revoked", "expired"])
def test_submission_rechecks_eligibility_and_restores_once_when_no_bank_call_started(
    eligible_scope, invalidated
):
    scope = eligible_scope
    result = reserve(scope)
    if invalidated == "revoked":
        later = scope.now + timedelta(seconds=1)
        attest(scope, attestation(scope, revoked=True, observed_at=later), now=later)
        at = later + timedelta(seconds=1)
    else:
        at = scope.now + timedelta(hours=2)
    assert claim(scope, result["id"], now=at) is False
    assert claim(scope, result["id"], now=at) is False
    with scope.ctx[0]() as db:
        row = db.get(PayoutRequest, UUID(result["id"]))
        assert row.state == "failed" and row.restored_at is not None
        assert row.submitted_at is None
    assert balances(scope)["seller_available"] == scope.total
    assert balances(scope)["seller_processing"] == 0
    assert_balanced(scope)


def test_durable_submission_claim_and_timeout_never_resend_or_restore_unknown_money(
    eligible_scope,
):
    scope = eligible_scope
    result = reserve(scope)
    sent = []

    def dispatch_once():
        if not claim(scope, result["id"]):
            return
        sent.append(result["reference"])
        # A synthetic I/O timeout occurs only after the submission fence committed.
        with scope.ctx[0].begin() as db:
            unknown = payouts.mark_unknown(db, UUID(result["id"]))
            assert unknown["state"] == "unknown"

    dispatch_once()
    dispatch_once()
    assert sent == [result["reference"]]
    assert balances(scope)["seller_processing"] == 10000
    assert balances(scope)["seller_available"] == scope.total - 10000
    assert observe(scope, observation(scope, result))["state"] == "succeeded"
    assert claim(scope, result["id"]) is False
    assert_balanced(scope)


def test_success_and_reversal_observations_are_once_and_old_pending_cannot_regress(
    eligible_scope,
):
    scope = eligible_scope
    result = reserve(scope)
    assert claim(scope, result["id"])
    pending = observation(scope, result, "pending")
    assert observe(scope, pending)["state"] == "pending"
    success = observation(scope, result, observed_at=scope.now + timedelta(seconds=3))
    assert observe(scope, success)["state"] == "succeeded"
    after_success = balances(scope)
    assert after_success["seller_processing"] == 0
    assert after_success["seller_available"] == scope.total - 10000
    assert observe(scope, success)["state"] == "succeeded"
    assert observe(scope, pending)["state"] == "succeeded"
    assert balances(scope) == after_success
    reversal = observation(
        scope, result, "reversed", observed_at=scope.now + timedelta(seconds=4)
    )
    assert observe(scope, reversal)["state"] == "reversed"
    assert observe(scope, reversal)["state"] == "reversed"
    assert balances(scope)["seller_available"] == scope.total
    with scope.ctx[0]() as db:
        kinds = list(
            db.scalars(
                select(LedgerJournal.kind).where(
                    LedgerJournal.order_id == scope.order_id
                )
            )
        )
        assert kinds.count("payout_settlement") == kinds.count("payout_reversal") == 1
    assert_balanced(scope)


def test_verified_failure_restores_available_once(eligible_scope):
    scope = eligible_scope
    result = reserve(scope)
    assert claim(scope, result["id"])
    failed = observation(scope, result, "failed")
    first = observe(scope, failed)
    assert first["state"] == "failed" and not first["restoration_pending"]
    assert observe(scope, failed) == first
    with scope.ctx[0].begin() as db:
        assert not payouts.reconcile_failed(db, UUID(result["id"]))[
            "restoration_pending"
        ]
    assert balances(scope)["seller_processing"] == 0
    assert balances(scope)["seller_available"] == scope.total
    assert_balanced(scope)


def test_failure_during_payment_recovery_stays_processing_until_trusted_resolution(
    eligible_scope,
):
    scope = eligible_scope
    result = reserve(scope)
    assert claim(scope, result["id"])
    extra = scope.observation.model_copy(
        update={
            "event_id": str(uuid4()),
            "charge_id": "failure-recovery-" + str(uuid4()),
        }
    )
    observe_payment(scope.ctx, extra)
    failed = observe(scope, observation(scope, result, "failed"))
    assert failed["state"] == "failed" and failed["restoration_pending"]
    assert balances(scope)["seller_processing"] == 10000
    with scope.ctx[0].begin() as db:
        assert payouts.reconcile_failed(db, UUID(result["id"]))["restoration_pending"]
    observe_payment(
        scope.ctx,
        extra.model_copy(
            update={"event_id": str(uuid4()), "outcome": "refunded", "funded_at": None}
        ),
    )
    for _ in range(2):
        with scope.ctx[0].begin() as db:
            assert not payouts.reconcile_failed(db, UUID(result["id"]))[
                "restoration_pending"
            ]
    assert balances(scope)["seller_processing"] == 0
    assert balances(scope)["seller_available"] == scope.total
    assert_balanced(scope)


@pytest.mark.parametrize(
    "changes",
    [
        {"amount_minor": 10001},
        {"fee_minor": 101},
        {"bank_net_minor": 9901},
        {"beneficiary_token": "different-beneficiary-token"},
        {"currency": "USD"},
    ],
)
def test_provider_receipt_binding_mismatches_are_quarantined_without_moving_money(
    eligible_scope, changes
):
    scope = eligible_scope
    result = reserve(scope)
    assert claim(scope, result["id"])
    before = balances(scope)
    fact = observation(scope, result, **changes)
    response = observe(scope, fact)
    assert response["reconciliation_required"]
    assert balances(scope) == before
    with scope.ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(PayoutConflict)
                .where(PayoutConflict.payout_id == UUID(result["id"]))
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(PayoutReceipt)
                .where(PayoutReceipt.payout_id == UUID(result["id"]))
            )
            == 0
        )
    observe(scope, fact)
    assert balances(scope) == before


def test_conflicting_event_identity_and_terminal_results_block_further_reservation(
    eligible_scope,
):
    scope = eligible_scope
    result = reserve(scope)
    assert claim(scope, result["id"])
    failed = observation(scope, result, "failed")
    assert observe(scope, failed)["state"] == "failed"
    inconsistent = failed.model_copy(
        update={
            "event_id": str(uuid4()),
            "outcome": "succeeded",
            "observed_at": scope.now + timedelta(seconds=3),
        }
    )
    assert observe(scope, inconsistent)["reconciliation_required"]
    with pytest.raises(HTTPException):
        reserve(scope)
    assert balances(scope)["seller_processing"] == 0
    assert balances(scope)["seller_available"] == scope.total


def test_one_native_provider_operation_cannot_settle_two_payouts(eligible_scope):
    scope = eligible_scope
    first, second = reserve(scope), reserve(scope)
    assert claim(scope, first["id"]) and claim(scope, second["id"])
    native = "one-native-operation-" + str(uuid4())
    assert (
        observe(scope, observation(scope, first, operation_id=native))["state"]
        == "succeeded"
    )
    before = balances(scope)
    denied = observe(scope, observation(scope, second, operation_id=native))
    assert denied["reconciliation_required"] and denied["state"] == "submitting"
    assert balances(scope) == before
    assert_balanced(scope)


def test_request_and_settlement_failures_roll_back_all_reservations_receipts_and_journals(
    eligible_scope, monkeypatch
):
    scope = eligible_scope
    value = payouts.Request(client_id=uuid4(), amount_minor=10000)
    quoted = quote(scope)
    with pytest.raises(RuntimeError), scope.ctx[0].begin() as db:
        payouts.request(db, db.get(User, scope.ctx[1]), value, quoted, now=scope.now)
        raise RuntimeError("Synthetic transaction interruption")
    with scope.ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(PayoutRequest)
                .where(PayoutRequest.store_id == scope.ctx[3])
            )
            == 0
        )
    assert balances(scope)["seller_available"] == scope.total
    result = reserve(scope, value, quoted)
    assert claim(scope, result["id"])
    before = balances(scope)
    original = ledger.post

    def fail(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("Synthetic post-journal interruption")

    with monkeypatch.context() as patch:
        patch.setattr(ledger, "post", fail)
        with pytest.raises(RuntimeError):
            observe(scope, observation(scope, result))
    assert balances(scope) == before
    with scope.ctx[0]() as db:
        assert db.get(PayoutRequest, UUID(result["id"])).state == "submitting"
        assert (
            db.scalar(
                select(func.count())
                .select_from(PayoutReceipt)
                .where(PayoutReceipt.payout_id == UUID(result["id"]))
            )
            == 0
        )
    assert observe(scope, observation(scope, result))["state"] == "succeeded"
    assert_balanced(scope)


def test_eligibility_allocation_receipt_and_conflict_evidence_is_immutable(
    eligible_scope,
):
    scope = eligible_scope
    result = reserve(scope)
    assert claim(scope, result["id"])
    fact = observation(scope, result, "pending")
    observe(scope, fact)
    observe(scope, fact.model_copy(update={"outcome": "succeeded"}))
    for model in [
        EligibilityAttestation,
        PayoutAllocation,
        PayoutReceipt,
        PayoutConflict,
    ]:
        table = model.__table__
        condition = (
            table.c.store_id == scope.ctx[3]
            if model is EligibilityAttestation
            else table.c.payout_id == UUID(result["id"])
        )
        with scope.ctx[0]() as db:
            row = db.execute(select(table).where(condition)).mappings().first()
        assert row is not None
        row_identity = and_(
            *(column == row[column.name] for column in table.primary_key.columns)
        )
        first_key = next(iter(table.primary_key.columns))
        for statement in [
            update(table).where(row_identity).values({first_key.name: row[first_key.name]}),
            delete(table).where(row_identity),
        ]:
            with pytest.raises(DBAPIError), scope.ctx[0].begin() as db:
                db.execute(statement)
    assert_balanced(scope)

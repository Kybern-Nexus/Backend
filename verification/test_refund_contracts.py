"""Actual DB refund consent, funding, bank fencing and conserved money/stock."""

# ruff: noqa: F401
import asyncio
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import (
    disputes,
    refund_plans,
    refund_runner,
    return_policy,
)
from api.modules.commerce import (
    refund_bank as bank,
)
from api.modules.commerce import (
    refund_execution as core,
)
from api.modules.commerce.after_sales_models import (
    AfterSaleSettlement,
    NetReleaseBasis,
    RefundBank,
    RefundOperation,
    RefundStockOutcome,
)
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.v1.app.user.models.user_model import User
from verification.test_item_disputes import (
    balances,
    buyer_cart,
    catalog,
    chat,
    funded_fixture,
    identity,
    open_dispute,
    opening,
    paid_dispute_scope,
    prepared,
    scenario,
    work,
)
from verification.test_mutual_resolutions import accept, propose

pytestmark = pytest.mark.integration


class Banks:
    def __init__(self, profile):
        self.provider = profile

    async def banks(self):
        return [{"code": "001", "name": "Synthetic bank"}]

    async def resolve(self, code, number, reference):
        return bank.Resolution(
            self.provider,
            code,
            number,
            "Synthetic Buyer",
            "opaque-synthetic-beneficiary",
            "verified-test-resolution",
        )


@pytest.fixture
def refund_scope(funded, monkeypatch):
    case = open_dispute(funded, opening(funded[4], "0.25"), now=utcnow())
    p = propose(funded, case, now=utcnow())
    accept(funded, case, p, now=utcnow())
    with funded[0][0]() as db:
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        profile = bank.provider(db, order)
    monkeypatch.setitem(bank.ADAPTERS, profile, Banks(profile))
    resolved = asyncio.run(
        bank.resolve(
            funded[0][0],
            funded[0][2],
            UUID(funded[1]["id"]),
            bank.Resolve(
                client_id=uuid4(), bank_code="001", account_number="0123456789"
            ),
        )
    )
    with funded[0][0].begin() as db:
        confirmed = bank.confirm(
            db,
            funded[0][2],
            UUID(funded[1]["id"]),
            bank.Confirm(resolution_id=UUID(resolved["id"]), acknowledged=True),
        )
    return funded, case, confirmed, profile


def quotation(scope, *, fee=0):
    funded, case, account, profile = scope
    with funded[0][0]() as db:
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        plan = refund_plans.scope(db, order, "dispute", UUID(case["id"]))
        parts = []
        for line in plan["items"]:
            item = db.get(LedgerItem, UUID(line["item_id"]))
            provider_fee = line["provider_fee_reversal_cap"]
            tax = line["buyer_tax_minor"] + line["seller_tax_reversal_cap"]
            for acc, amount in [
                ("commission_pending", line["commission_reversal_minor"]),
                ("fulfilment_pending", line["delivery_minor"]),
                ("taxes_payable", tax),
                ("provider_fees_payable", provider_fee),
            ]:
                if amount:
                    parts.append(
                        core.Funding(item_id=item.id, account=acc, amount_minor=amount)
                    )
            needed = (
                line["amount_minor"]
                - line["commission_reversal_minor"]
                - line["delivery_minor"]
                - tax
                - provider_fee
                + fee
            )
            for acc in ["seller_disputed", "seller_held", "seller_available"]:
                take = min(needed, core.balance(db, item.id, acc))
                if take:
                    parts.append(
                        core.Funding(item_id=item.id, account=acc, amount_minor=take)
                    )
                    needed -= take
            assert needed == 0
        q = core.Quote(
            provider=profile,
            currency="NGN",
            source_version=UUID(plan["version"]),
            amount_minor=plan["amount_minor"],
            fee_minor=fee,
            funding=parts,
            provider_fees_refundable=True,
            expires_at=utcnow() + timedelta(minutes=5),
            evidence_reference=str(uuid4()),
        )
        return plan, q


def prepare(scope):
    funded, case, account, _ = scope
    plan, q = quotation(scope)
    with funded[0][0].begin() as db:
        dto = core.prepare(
            db,
            UUID(funded[1]["id"]),
            UUID(account["id"]),
            "dispute",
            UUID(case["id"]),
            q,
            uuid4(),
        )
        row = db.scalar(
            select(RefundOperation).where(RefundOperation.reference == dto["reference"])
        )
        return row.id, dto


def fact(scope, ident, *, outcome="succeeded", event=None, net=None):
    funded, _, _, profile = scope
    with funded[0][0]() as db:
        row = db.get(RefundOperation, ident)
        return core.Result(
            provider=profile,
            currency="NGN",
            reference=row.reference,
            event_id=event or str(uuid4()),
            external_operation_id="synthetic-" + str(ident),
            outcome=outcome,
            amount_minor=row.amount_minor,
            bank_net_minor=(row.amount_minor if outcome == "succeeded" else 0)
            if net is None
            else net,
            beneficiary_digest=core.ledger.digest("opaque-synthetic-beneficiary"),
            observed_at=utcnow(),
        )


def test_bank_name_and_token_are_private_and_require_explicit_confirmation(
    refund_scope,
):
    funded, case, account, profile = refund_scope
    assert (
        account["account_last_four"] == "6789"
        and "account_number" not in account
        and "beneficiary_token" not in account
    )
    with funded[0][0]() as db:
        row = db.get(RefundBank, UUID(account["id"]))
        assert (
            "0123456789" not in row.ciphertext
            and "Synthetic Buyer" not in row.ciphertext
            and "opaque-synthetic" not in row.ciphertext
        )
        with pytest.raises(HTTPException):
            bank.owned(db, uuid4(), row.order_id)
    with funded[0][0].begin() as db, pytest.raises(HTTPException):
        bank.confirm(
            db,
            funded[0][2],
            UUID(funded[1]["id"]),
            bank.Confirm(resolution_id=UUID(account["id"]), acknowledged=False),
        )


def test_refund_preparation_reserves_funding_but_does_not_move_money(refund_scope):
    funded, *_ = refund_scope
    before = balances(funded)
    ident, dto = prepare(refund_scope)
    assert (
        dto["state"] == "prepared"
        and not dto["refund_completed"]
        and balances(funded) == before
    )
    with funded[0][0]() as db:
        row = db.get(RefundOperation, ident)
        assert (
            sum(i["amount_minor"] for i in row.funding)
            == row.amount_minor + row.fee_minor
        )
        assert core.reserved(db, funded[4], "seller_disputed") > 0


def test_verified_full_bank_amount_books_once_and_closes_exact_quantity(refund_scope):
    funded, case, *_ = refund_scope
    ident, dto = prepare(refund_scope)
    with funded[0][0].begin() as db:
        assert core.claim(db, ident)
    success = fact(refund_scope, ident)
    with funded[0][0].begin() as db:
        result = core.observe(db, ident, success)
    assert result["refund_completed"]
    before = balances(funded)
    with funded[0][0].begin() as db:
        assert core.observe(db, ident, success)["refund_completed"]
    assert balances(funded) == before
    with funded[0][0]() as db:
        assert (
            len(
                list(
                    db.scalars(
                        select(AfterSaleSettlement).where(
                            AfterSaleSettlement.operation_id == ident
                        )
                    )
                )
            )
            == 1
        )
        assert disputes.held_quantity(db, funded[4]) == 0
        from api.modules.commerce.after_sales_settlement import retired

        assert retired(db, funded[4]) == refund_plans.decimal_quantity("0.25")
        assert db.scalar(
            select(NetReleaseBasis).where(NetReleaseBasis.item_id == funded[4])
        )


def test_incomplete_bank_credit_is_quarantined_without_claiming_refund(refund_scope):
    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    before = balances(funded)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        result = core.observe(db, ident, fact(refund_scope, ident, net=1))
    assert (
        result["state"] == "needs_review"
        and not result["refund_completed"]
        and balances(funded) == before
    )


def test_timeout_and_replay_lookup_same_reference_without_second_submit(
    refund_scope, monkeypatch
):
    funded, _, _, profile = refund_scope
    ident, _ = prepare(refund_scope)

    class Payments:
        provider = profile

        def __init__(self):
            self.sent = 0
            self.lookups = 0

        async def submit(self, request):
            self.sent += 1
            raise TimeoutError()

        async def lookup(self, reference):
            self.lookups += 1
            return fact(refund_scope, ident)

    adapter = Payments()
    monkeypatch.setitem(core.ADAPTERS, profile, adapter)
    first = asyncio.run(refund_runner.execute(funded[0][0], ident))
    assert first["state"] == "unknown"
    second = asyncio.run(refund_runner.execute(funded[0][0], ident))
    assert second["state"] == "succeeded" and adapter.sent == 1 and adapter.lookups == 1


def test_purchased_policy_defaults_and_versioned_edits_do_not_rewrite_prior_snapshot(
    refund_scope,
):
    funded, *_ = refund_scope
    with funded[0][0].begin() as db:
        user = db.get(User, funded[0][1])
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        frozen = order.snapshot["return_policy"]
        before = return_policy.snapshot(db, order.store_id)
        current = return_policy.update(
            db,
            user,
            return_policy.Update(
                client_id=uuid4(),
                expected_revision=before["revision"],
                change_of_mind_enabled=True,
                window_days=14,
            ),
        )
        assert (
            current["terms"]["window_days"] == 14
            and not frozen["terms"]["change_of_mind_enabled"]
        )
        assert order.snapshot["return_policy"] == frozen
    # Policy audit belongs to the synthetic store's own cascade cleanup.


def test_late_pending_evidence_does_not_reverse_confirmed_bank_payment(refund_scope):
    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    success = fact(refund_scope, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, success)
    before = balances(funded)
    pending = fact(refund_scope, ident, outcome="pending")
    with funded[0][0].begin() as db:
        result = core.observe(db, ident, pending)
        assert result["state"] == "succeeded" and result["refund_completed"]
    assert balances(funded) == before


def test_later_conflict_keeps_paid_fact_and_retired_quantity(refund_scope):
    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident))
    before = balances(funded)
    with funded[0][0].begin() as db:
        result = core.observe(db, ident, fact(refund_scope, ident, outcome="failed"))
        assert result["state"] == "needs_review" and result["refund_completed"]
        qty, fault_qty = refund_plans.previous_quantities(db, funded[4])
        assert qty == fault_qty == refund_plans.decimal_quantity("0.25")
    assert balances(funded) == before


def test_refund_overview_hides_private_bank_and_merchant_basis(refund_scope):
    from api.modules.commerce.after_sales_http import overview

    funded, *_ = refund_scope
    prepare(refund_scope)
    with funded[0][0]() as db:
        order_id = UUID(funded[1]["id"])
        buyer = overview(db, db.get(User, funded[0][2]), order_id)
        merchant = overview(db, db.get(User, funded[0][1]), order_id)
        assert buyer["bank"]["account_last_four"] == "6789"
        assert merchant["bank"] is None
        assert not merchant["bank_verification_available"]
        for source in buyer["sources"] + buyer["operations"]:
            for line in source["items"]:
                assert "basis_after" not in line
                assert "commission_reversal_minor" not in line
                assert "provider_fee_reversal_cap" not in line
        assert "fee_minor" not in buyer["operations"][0]


def test_expired_unsubmitted_quote_cancels_and_queues_fresh_check(refund_scope):
    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        row = db.get(RefundOperation, ident)
        assert core.claim(db, ident, now=row.expires_at) is None
        assert row.state == "cancelled" and row.submitted_at is None
        from api.infrastructure.jobs.models import OutboxEvent

        assert db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "commerce.refund.prepare",
                OutboxEvent.refs["order_id"].astext == str(row.order_id),
            )
        )


def test_new_bank_resolution_cannot_redirect_an_existing_refund(refund_scope):
    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    resolved = asyncio.run(
        bank.resolve(
            funded[0][0],
            funded[0][2],
            UUID(funded[1]["id"]),
            bank.Resolve(
                client_id=uuid4(), bank_code="001", account_number="9876543210"
            ),
        )
    )
    with funded[0][0].begin() as db:
        bank.confirm(
            db,
            funded[0][2],
            UUID(funded[1]["id"]),
            bank.Confirm(resolution_id=UUID(resolved["id"]), acknowledged=True),
        )
        assert core.claim(db, ident) is None
        row = db.get(RefundOperation, ident)
        assert row.state == "cancelled" and row.submitted_at is None
        assert row.bank_id != UUID(resolved["id"])


def test_refund_cannot_be_funded_with_an_unrelated_item(refund_scope):
    funded, case, account, _ = refund_scope
    _, quote = quotation(refund_scope)
    wrong = quote.model_copy(
        update={
            "funding": [
                part.model_copy(update={"item_id": uuid4()}) for part in quote.funding
            ]
        }
    )
    with funded[0][0].begin() as db, pytest.raises(HTTPException):
        core.prepare(
            db,
            UUID(funded[1]["id"]),
            UUID(account["id"]),
            "dispute",
            UUID(case["id"]),
            wrong,
            uuid4(),
        )


def test_refunded_quantities_are_not_available_for_another_claim(refund_scope):
    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident))
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        item = db.get(LedgerItem, funded[4])
        available = next(
            line
            for line in disputes.summary(db, order)["available_items"]
            if line["item_id"] == str(item.id)
        )
        assert refund_plans.decimal_quantity(
            available["remaining_quantity"]
        ) == item.quantity - refund_plans.decimal_quantity("0.25")


def test_no_return_refund_does_not_restore_unreceived_stock(refund_scope):
    from api.modules.commerce.after_sales_settlement import stock

    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident))
    with funded[0][0].begin() as db, pytest.raises(HTTPException):
        settlement = db.scalar(
            select(AfterSaleSettlement).where(AfterSaleSettlement.operation_id == ident)
        )
        stock(db, funded[0][1], settlement.id, uuid4(), "restock", True)


def test_pending_refund_pauses_handover_then_retires_packing_quantities(refund_scope):
    from api.modules.commerce import fulfilment_scope

    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        pending = fulfilment_scope.plan(db, order)
        assert pending["refund_pending"]
        with pytest.raises(HTTPException):
            fulfilment_scope.validate(
                pending,
                SimpleNamespace(expected_scope_version=pending["scope_version"]),
                physical=True,
            )
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident))
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        current = fulfilment_scope.plan(db, order)
        item = db.get(LedgerItem, funded[4])
        assert not current["refund_pending"] and current["partial"]
        assert refund_plans.decimal_quantity(
            current["item_quantities"][str(item.id)]
        ) == item.quantity - refund_plans.decimal_quantity("0.25")
        assert current["scope_version"] != pending["scope_version"]


class ReviewAuthority:
    def verify(self, db, evidence):
        assert db.bind.url.database == "backend_verify"
        return True


def review_fact(scope, ident, action, *, result=None, final=False):
    from api.modules.commerce.refund_reconciliation import Review

    funded, *_ = scope
    with funded[0][0]() as db:
        row = db.get(RefundOperation, ident)
        return Review(
            provider=row.provider,
            event_id=str(uuid4()),
            operation_id=row.id,
            reference=row.reference,
            amount_minor=row.amount_minor,
            beneficiary_digest=core.ledger.digest("opaque-synthetic-beneficiary"),
            action=action,
            result=result,
            no_credit_final=final,
            observed_at=result.observed_at if result else utcnow(),
        )


def test_quarantined_refund_needs_authority_then_books_verified_credit_once(
    refund_scope,
):
    from api.modules.commerce import refund_reconciliation as recovery

    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        assert (
            core.observe(db, ident, fact(refund_scope, ident, net=1))["state"]
            == "needs_review"
        )
    evidence = review_fact(
        refund_scope, ident, "confirm_paid", result=fact(refund_scope, ident)
    )
    with funded[0][0].begin() as db, pytest.raises(HTTPException):
        recovery.apply(db, evidence)
    with funded[0][0].begin() as db:
        assert recovery.apply(db, evidence, authority=ReviewAuthority())[
            "refund_completed"
        ]
    before = balances(funded)
    with funded[0][0].begin() as db:
        assert (
            recovery.apply(db, evidence, authority=ReviewAuthority())["state"]
            == "succeeded"
        )
    assert balances(funded) == before


def test_failed_refund_reserves_money_until_verified_final_no_credit(refund_scope):
    from api.modules.commerce import refund_reconciliation as recovery

    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident, outcome="failed"))
        assert core.reserved(db, funded[4], "seller_disputed") > 0
    with funded[0][0].begin() as db, pytest.raises(HTTPException):
        recovery.apply(
            db,
            review_fact(refund_scope, ident, "close_unpaid"),
            authority=ReviewAuthority(),
        )
    with funded[0][0].begin() as db:
        recovery.apply(
            db,
            review_fact(refund_scope, ident, "close_unpaid", final=True),
            authority=ReviewAuthority(),
        )
        assert core.reserved(db, funded[4], "seller_disputed") == 0
    replacement, _ = prepare(refund_scope)
    assert replacement != ident
    with funded[0][0].begin() as db:
        result = core.observe(db, ident, fact(refund_scope, ident))
        assert result["reconciliation_required"]
        assert db.get(RefundOperation, replacement).state == "needs_review"
        assert db.get(RefundOperation, ident).state == "cancelled"


def test_review_restarts_lookup_without_authorizing_another_submission(
    refund_scope, monkeypatch
):
    from api.modules.commerce import refund_reconciliation as recovery

    funded, _, _, profile = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
        db.get(RefundOperation, ident).state = "needs_review"
    evidence = review_fact(refund_scope, ident, "resume_lookup")
    with funded[0][0].begin() as db:
        recovery.apply(db, evidence, authority=ReviewAuthority())

    class LookupOnly:
        provider = profile

        async def submit(self, request):
            pytest.fail("A reviewed uncertain refund must never be submitted again")

        async def lookup(self, reference):
            return fact(refund_scope, ident)

    monkeypatch.setitem(core.ADAPTERS, profile, LookupOnly())
    assert asyncio.run(refund_runner.execute(funded[0][0], ident))["refund_completed"]


def test_settled_case_is_not_complete_while_other_goods_remain_unconfirmed(
    refund_scope,
):
    from api.modules.commerce import orders

    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident))
        value = orders.output(db.get(CheckoutOrder, UUID(funded[1]["id"])), db=db)
        assert value["status"] == "paid"
        assert not value["completion"]["complete"]
        assert not value["completion"]["refund_pending"]
        assert value["disputes"]["cases"][0]["settlement_complete"]


def test_fully_refunded_paid_order_completes_without_inventing_handover(refund_scope):
    from api.modules.commerce import orders

    funded, _, account, profile = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident))
        item = db.get(LedgerItem, funded[4])
        remaining = item.quantity - refund_plans.decimal_quantity("0.25")
    case = open_dispute(funded, opening(funded[4], str(remaining)), now=utcnow())
    proposal = propose(funded, case, now=utcnow())
    accept(funded, case, proposal, now=utcnow())
    scope = funded, case, account, profile
    other, _ = prepare(scope)
    with funded[0][0].begin() as db:
        core.claim(db, other)
    with funded[0][0].begin() as db:
        core.observe(db, other, fact(scope, other))
        result = orders.output(db.get(CheckoutOrder, UUID(funded[1]["id"])), db=db)
        assert result["status"] == "paid"
        assert (
            result["completion"]["complete"]
            and result["completion"]["all_items_refunded"]
        )
        assert not result["fulfilment_tracking"]["handover_verified"]
        from api.modules.commerce.order_completion import project

        assert project(
            db,
            db.get(CheckoutOrder, UUID(funded[1]["id"])),
            result["fulfilment_tracking"],
            {"has_more": True, "cases": []},
        )["complete"]

        from api.modules.pricepal.ledger_purchases import LOCAL_LEDGER_PURCHASES
        from api.modules.pricepal.purchases import PurchaseScope

        history = LOCAL_LEDGER_PURCHASES.read(
            db, PurchaseScope(funded[0][3], funded[0][2]), as_of=utcnow()
        )
        assert history.complete and history.completed_count == 0


def test_database_rejects_old_packing_quantity_after_verified_refund(refund_scope):
    from sqlalchemy.exc import DBAPIError
    from api.modules.commerce.packing_models import PackingScope
    from api.modules.commerce import fulfilment_scope, shipments

    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident))
    with funded[0][0].begin() as db:
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        item = db.get(LedgerItem, funded[4])
        current = fulfilment_scope.plan(db, order)
        with pytest.raises(DBAPIError), db.begin_nested():
            db.add(
                PackingScope(
                    id=uuid4(),
                    order_id=order.id,
                    client_id=uuid4(),
                    fingerprint="a" * 64,
                    scope_version=UUID(current["scope_version"]),
                    quantities={str(item.id): str(item.quantity)},
                    sequence=1,
                    occurred_at=utcnow(),
                )
            )
            db.flush()
        command = shipments.Packing(
            client_id=uuid4(),
            expected_revision=0,
            expected_scope_version=current["scope_version"],
            selection_checked=True,
            packed=True,
        )
        recorded = fulfilment_scope.record(db, order, command, current, utcnow())
        assert recorded.quantities == current["item_quantities"]


def test_database_rejects_review_generation_without_immutable_evidence(refund_scope):
    from sqlalchemy.exc import DBAPIError

    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db, pytest.raises(DBAPIError):
        row = db.get(RefundOperation, ident)
        row.review_generation += 1
        db.flush()


def test_concurrent_refund_preparation_and_pickup_keep_one_physical_scope(refund_scope):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from api.modules.commerce import fulfilment_scope
    from verification.test_local_coverage_scope import pack, lifecycle

    funded, case, account, _ = refund_scope
    pack(funded, at=utcnow())
    lifecycle(funded, "ready", merchant=True, at=utcnow())
    lifecycle(funded, "notice", at=utcnow())
    issued = lifecycle(funded, "code", at=utcnow())
    _, quote = quotation(refund_scope)
    barrier = Barrier(2)

    def refund():
        barrier.wait()
        with funded[0][0].begin() as db:
            return core.prepare(
                db,
                UUID(funded[1]["id"]),
                UUID(account["id"]),
                "dispute",
                UUID(case["id"]),
                quote,
                uuid4(),
            )

    def handover():
        barrier.wait()
        try:
            return lifecycle(
                funded, "handover", merchant=True, code=issued["code"], at=utcnow()
            )
        except HTTPException as exc:
            assert exc.status_code == 409
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(refund), pool.submit(handover)
        prepared, physical = a.result(timeout=15), b.result(timeout=15)
    with funded[0][0].begin() as db:
        row = db.scalar(
            select(RefundOperation).where(
                RefundOperation.reference == prepared["reference"]
            )
        )
        ident = row.id
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident))
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        item = db.get(LedgerItem, funded[4])
        scope = fulfilment_scope.plan(db, order)
        expected = (
            item.quantity
            if physical
            else item.quantity - refund_plans.decimal_quantity("0.25")
        )
        assert (
            refund_plans.decimal_quantity(scope["item_quantities"][str(item.id)])
            == expected
        )


def test_final_bank_credit_is_not_blocked_by_exhausted_lookup_reviews(refund_scope):
    from api.modules.commerce import refund_reconciliation as recovery

    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
        db.get(RefundOperation, ident).state = "needs_review"
    for _ in range(3):
        with funded[0][0].begin() as db:
            recovery.apply(
                db,
                review_fact(refund_scope, ident, "resume_lookup"),
                authority=ReviewAuthority(),
            )
            db.get(RefundOperation, ident).state = "needs_review"
    with funded[0][0].begin() as db, pytest.raises(HTTPException):
        recovery.apply(
            db,
            review_fact(refund_scope, ident, "resume_lookup"),
            authority=ReviewAuthority(),
        )
    evidence = review_fact(
        refund_scope, ident, "confirm_paid", result=fact(refund_scope, ident)
    )
    with funded[0][0].begin() as db:
        result = recovery.apply(db, evidence, authority=ReviewAuthority())
        assert result["refund_completed"]
        assert db.get(RefundOperation, ident).review_generation == 4


def test_verified_merchant_funding_is_audited_once_and_not_unearned_sale_income(
    refund_scope,
):
    from api.modules.commerce import refund_supplements as supplements

    funded, case, _, profile = refund_scope
    evidence = supplements.VerifiedFunding(
        provider=profile,
        event_id=str(uuid4()),
        order_id=UUID(funded[1]["id"]),
        item_id=funded[4],
        source_kind="dispute",
        source_id=UUID(case["id"]),
        amount_minor=100,
        observed_at=utcnow(),
    )
    with funded[0][0].begin() as db, pytest.raises(HTTPException):
        supplements.record(db, evidence)
    with funded[0][0].begin() as db:
        row = supplements.record(db, evidence, authority=ReviewAuthority())
        ident = row.id
        assert supplements.total(db, funded[4]) == 100
        assert supplements.consumed(db, funded[4]) == 0
    before = balances(funded)
    with funded[0][0].begin() as db:
        assert supplements.record(db, evidence, authority=ReviewAuthority()).id == ident
    assert balances(funded) == before
    with funded[0][0].begin() as db, pytest.raises(HTTPException):
        supplements.record(
            db,
            evidence.model_copy(update={"amount_minor": 101}),
            authority=ReviewAuthority(),
        )

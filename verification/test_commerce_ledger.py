"""Real PostgreSQL conservation, append-only audit and provider-neutral reconciliation."""

# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4
import json
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, func, update, delete, text
from sqlalchemy.exc import DBAPIError
from verification.test_payment_stock_coordination import (
    scenario as scenario,
    prepared,
    buyer_cart,
    chat,
    catalog,
    identity,
    work,
    body,
    quote,
    begin,
    evidence,
    observe,
)
from api.modules.commerce import ledger, payments, orders
from api.modules.commerce.ledger_models import LedgerJournal, LedgerEntry, LedgerItem
from api.modules.commerce.payment_models import (
    PaymentAttempt,
    PaymentReceipt,
    StockAllocation,
)
from api.modules.catalog.models import CatalogVariant
from api.infrastructure.jobs.models import utcnow
from api.v1.app.user.models.user_model import User

pytestmark = pytest.mark.integration


@pytest.fixture
def funded(scenario):
    ctx, order = scenario
    q = quote(order).model_dump()
    keys = list(q["provider_fees"])
    q["provider_fees"] = {key: 17 for key in keys}
    q["buyer_taxes"] = {key: 11 for key in keys}
    q["seller_taxes"] = {key: 7 for key in keys}
    aid = begin(ctx, order, payments.TrustedCheckoutQuote.model_validate(q))
    obs = evidence(ctx, aid, funded_at=utcnow())
    observe(ctx, obs, now=utcnow())
    with ctx[0]() as db:
        item = db.scalar(select(LedgerItem).where(LedgerItem.attempt_id == aid))
        return ctx, order, aid, obs, item.id


def journals(db, order):
    return list(
        db.scalars(
            select(LedgerJournal).where(LedgerJournal.order_id == UUID(order["id"]))
        )
    )


def test_paid_allocations_balance_and_do_not_earn_or_release_commission(funded):
    ctx, order, aid, obs, item_id = funded
    with ctx[0]() as db:
        rows = journals(db, order)
        assert {row.kind for row in rows} == {"funding", "sale_allocation"}
        for row in rows:
            entries = list(
                db.scalars(select(LedgerEntry).where(LedgerEntry.journal_id == row.id))
            )
            assert row.sealed and len(entries) == row.entry_count
            assert sum(e.amount_minor for e in entries) == 0
            assert (
                sum(e.amount_minor for e in entries if e.amount_minor > 0)
                == row.amount_minor
            )
        item = db.get(LedgerItem, item_id)
        assert (
            item.seller_net_minor + item.commission_minor + 17 + 7
            == item.paid_merchandise_minor
        )
        assert item.commission_minor == (item.commission_basis_minor * 3 + 50) // 100
        assert item.buyer_tax_minor == 11
        assert (
            item.terms["selection"]["product_name"]
            == order["snapshot"]["items"][0]["product_name"]
        )
        assert ledger.item_balances(db, item_id) == dict(
            seller_held=item.seller_net_minor,
            seller_available=0,
            seller_processing=0,
            seller_disputed=0,
        )
        accounts = set(
            db.scalars(
                select(LedgerEntry.account).where(LedgerEntry.item_id == item_id)
            )
        )
        assert "commission_pending" in accounts
        assert ledger.observation_issues(db, UUID(order["id"]))["passed"]
        summary = ledger.merchant_summary(db, db.get(User, ctx[1]))
        assert summary["held_minor"] == str(item.seller_net_minor)
        assert summary["available_minor"] == "0" and not summary["withdrawals_enabled"]
        assert not summary["custody_provider_verified"]


def test_cash_and_sale_replay_concurrently_once(funded):
    ctx, order, aid, obs, item_id = funded
    observations = [obs.model_copy(update={"event_id": str(uuid4())}) for _ in range(3)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        assert all(
            r["state"] == "confirmed"
            for r in pool.map(lambda value: observe(ctx, value), observations)
        )
    with ctx[0]() as db:
        assert len(journals(db, order)) == 2
        assert (
            db.scalar(
                select(func.count())
                .select_from(LedgerItem)
                .where(LedgerItem.order_id == UUID(order["id"]))
            )
            == 1
        )
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 9


def test_recovery_cash_never_becomes_seller_proceeds(scenario):
    ctx, order = scenario
    aid = begin(ctx, order)
    obs = evidence(ctx, aid)
    with ctx[0].begin() as db:
        db.get(CatalogVariant, body(ctx).variant_id).on_hand_base = 0
    assert observe(ctx, obs)["state"] == "refund_required"
    with ctx[0]() as db:
        assert [row.kind for row in journals(db, order)] == ["funding"]
        assert ledger.merchant_summary(db, db.get(User, ctx[1]))["held_minor"] == "0"
    observe(ctx, evidence(ctx, aid, outcome="refunded", funded_at=None))
    with ctx[0]() as db:
        assert {row.kind for row in journals(db, order)} == {"funding", "refund"}
        assert (
            db.scalar(
                select(func.sum(LedgerEntry.amount_minor))
                .join(LedgerJournal)
                .where(
                    LedgerJournal.order_id == UUID(order["id"]),
                    LedgerEntry.account == "provider_clearing",
                )
            )
            == 0
        )
        assert ledger.observation_issues(db, UUID(order["id"]))["passed"]


def test_refund_before_capture_is_recorded_without_inventing_a_sale(scenario):
    ctx, order = scenario
    aid = begin(ctx, order)
    observe(ctx, evidence(ctx, aid, outcome="refunded", funded_at=None))
    observe(ctx, evidence(ctx, aid))
    with ctx[0]() as db:
        assert {row.kind for row in journals(db, order)} == {"funding", "refund"}
        assert not db.scalar(
            select(LedgerItem.id).where(LedgerItem.order_id == UUID(order["id"]))
        )
        assert (
            db.scalar(
                select(func.sum(LedgerEntry.amount_minor))
                .join(LedgerJournal)
                .where(
                    LedgerJournal.order_id == UUID(order["id"]),
                    LedgerEntry.account == "provider_clearing",
                )
            )
            == 0
        )


def test_conflicting_receipt_amounts_are_reconciliation_exceptions(funded):
    ctx, order, aid, obs, item_id = funded
    observe(
        ctx,
        obs.model_copy(
            update={"event_id": str(uuid4()), "amount_minor": obs.amount_minor + 1}
        ),
    )
    with ctx[0]() as db:
        assert len(journals(db, order)) == 2
        report = ledger.observation_issues(db, UUID(order["id"]))
        assert not report["passed"]
        assert any(i["reason"] == "receipt_journal_mismatch" for i in report["issues"])


def test_extra_charge_has_separate_unallocated_cash(funded):
    ctx, order, aid, obs, item_id = funded
    observe(
        ctx,
        obs.model_copy(
            update={"event_id": str(uuid4()), "charge_id": "extra-" + str(uuid4())}
        ),
    )
    with ctx[0]() as db:
        assert [row.kind for row in journals(db, order)].count("funding") == 2
        assert (
            db.scalar(
                select(func.count())
                .select_from(LedgerItem)
                .where(LedgerItem.attempt_id == aid)
            )
            == 1
        )
        assert ledger.merchant_summary(db, db.get(User, ctx[1]))[
            "reconciliation_required"
        ]


def transfer_command(amount, **changes):
    return ledger.ProceedsTransfer(
        **(
            {
                "operation_id": uuid4(),
                "authority_id": "synthetic-confirmed-receipt",
                "authority_kind": "receipt_confirmed",
                "source": "seller_held",
                "target": "seller_available",
                "amount_minor": amount,
            }
            | changes
        )
    )


def test_proceeds_states_conserve_and_replay_without_double_movement(funded):
    ctx, order, aid, obs, item_id = funded
    command = transfer_command(100)
    with ctx[0].begin() as db:
        first = ledger.transfer(db, ctx[3], item_id, command).id
    with ctx[0].begin() as db:
        assert ledger.transfer(db, ctx[3], item_id, command).id == first
        ledger.transfer(
            db,
            ctx[3],
            item_id,
            transfer_command(
                40,
                source="seller_available",
                target="seller_disputed",
                authority_kind="dispute_opened",
            ),
        )
        ledger.transfer(
            db,
            ctx[3],
            item_id,
            transfer_command(
                60,
                source="seller_available",
                target="seller_processing",
                authority_kind="payout_requested",
            ),
        )
        b = ledger.item_balances(db, item_id)
        assert (
            b["seller_available"] == 0
            and b["seller_disputed"] == 40
            and b["seller_processing"] == 60
        )
        assert sum(b.values()) == db.get(LedgerItem, item_id).seller_net_minor
    with pytest.raises(HTTPException):
        with ctx[0].begin() as db:
            ledger.transfer(
                db,
                ctx[3],
                item_id,
                command.model_copy(update={"authority_id": "changed"}),
            )
    with pytest.raises(HTTPException):
        with ctx[0].begin() as db:
            ledger.transfer(db, uuid4(), item_id, command)


def test_concurrent_proceeds_cannot_overdraw_a_bucket(funded):
    ctx, order, aid, obs, item_id = funded
    with ctx[0]() as db:
        net = db.get(LedgerItem, item_id).seller_net_minor

    def move(_):
        try:
            with ctx[0].begin() as db:
                ledger.transfer(db, ctx[3], item_id, transfer_command(net))
            return "moved"
        except HTTPException:
            return "insufficient"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(move, range(2))) == ["insufficient", "moved"]
    with ctx[0]() as db:
        assert ledger.item_balances(db, item_id)["seller_available"] == net
        assert ledger.item_balances(db, item_id)["seller_held"] == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"amount_minor": True},
        {"amount_minor": 1.2},
        {"amount_minor": 0},
        {"source": "seller_disputed", "authority_kind": "release_deadline"},
        {
            "source": "seller_held",
            "target": "seller_processing",
            "authority_kind": "payout_requested",
        },
    ],
)
def test_transfer_contract_rejects_unsafe_or_ambiguous_transitions(changes):
    with pytest.raises(ValidationError):
        transfer_command(1, **changes)


def test_partial_quantity_entitlements_conserve_final_kobo_and_do_not_round_each_request(
    funded,
):
    ctx, order, aid, obs, item_id = funded
    with ctx[0]() as db:
        item = db.get(LedgerItem, item_id)
        # Mathematical entitlement test; owning return workflow validates units
        # and persists cumulative quantities before any actual refund operation.
        previous = dict.fromkeys(
            [
                "merchandise_refund_minor",
                "commission_reversal_minor",
                "original_delivery_refund_minor",
            ],
            0,
        )
        deltas = []
        for fraction in ["0.333333", "0.666666", "1"]:
            result = ledger.refund_entitlements(
                item, refunded_quantity=fraction, seller_fault_quantity=fraction
            )
            deltas.append({k: result[k] - previous[k] for k in previous})
            previous = result
        assert (
            sum(d["merchandise_refund_minor"] for d in deltas)
            == item.paid_merchandise_minor
        )
        assert (
            sum(d["commission_reversal_minor"] for d in deltas) == item.commission_minor
        )
        assert (
            ledger.refund_entitlements(
                item, refunded_quantity="1", seller_fault_quantity="0"
            )["original_delivery_refund_minor"]
            == 0
        )
        with pytest.raises(ValueError):
            ledger.refund_entitlements(
                item, refunded_quantity="1.1", seller_fault_quantity="0"
            )


@pytest.mark.parametrize("target", ["journal", "entry", "item", "append"])
def test_database_rejects_mutation_or_append_to_sealed_history(funded, target):
    ctx, order, aid, obs, item_id = funded
    with pytest.raises(DBAPIError):
        with ctx[0].begin() as db:
            journal = journals(db, order)[0]
            if target == "journal":
                db.execute(
                    update(LedgerJournal)
                    .where(LedgerJournal.id == journal.id)
                    .values(provenance={"changed": True})
                )
            elif target == "entry":
                db.execute(
                    delete(LedgerEntry).where(LedgerEntry.journal_id == journal.id)
                )
            elif target == "item":
                db.execute(
                    update(LedgerItem)
                    .where(LedgerItem.id == item_id)
                    .values(commission_minor=0)
                )
            else:
                db.add(
                    LedgerEntry(
                        journal_id=journal.id,
                        ordinal=4999,
                        account="provider_clearing",
                        amount_minor=1,
                    )
                )
                db.flush()


@pytest.mark.parametrize("sealed,delta", [(False, 0), (True, 1), (True, 0)])
def test_database_requires_complete_sealed_balanced_journals(funded, sealed, delta):
    ctx, order, aid, obs, item_id = funded
    with pytest.raises(DBAPIError):
        with ctx[0].begin() as db:
            row = LedgerJournal(
                order_id=UUID(order["id"]),
                attempt_id=aid,
                source_key=uuid4().hex,
                fingerprint=uuid4().hex,
                provenance={},
                kind="funding",
                provider=obs.provider,
                currency="NGN",
                amount_minor=100,
                entry_count=3 if delta == 0 and sealed else 2,
                effective_at=utcnow(),
                recorded_at=utcnow(),
                sealed=False,
            )
            db.add(row)
            db.flush()
            db.add_all(
                [
                    LedgerEntry(
                        journal_id=row.id,
                        ordinal=1,
                        account="provider_clearing",
                        amount_minor=100,
                    ),
                    LedgerEntry(
                        journal_id=row.id,
                        ordinal=2,
                        account="provider_unallocated",
                        amount_minor=-100 + delta,
                    ),
                ]
            )
            db.flush()
            if sealed:
                row.sealed = True
                db.flush()
            db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def test_ledger_failure_rolls_back_payment_receipt_stock_and_allocations(
    scenario, monkeypatch
):
    ctx, order = scenario
    aid = begin(ctx, order)
    original = ledger.allocate_paid

    def fail(db, attempt, order, *, now):
        original(db, attempt, order, now=now)
        raise RuntimeError("Synthetic failure after journal sealing")

    monkeypatch.setattr(ledger, "allocate_paid", fail)
    with pytest.raises(RuntimeError):
        observe(ctx, evidence(ctx, aid))
    with ctx[0]() as db:
        assert journals(db, order) == []
        assert not db.scalar(
            select(LedgerItem.id).where(LedgerItem.order_id == UUID(order["id"]))
        )
        assert db.get(PaymentAttempt, aid).state == "created"
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 10
        assert not db.scalar(
            select(PaymentReceipt.id).where(PaymentReceipt.attempt_id == aid)
        )
        assert not db.scalar(
            select(StockAllocation.id).where(
                StockAllocation.order_id == UUID(order["id"])
            )
        )


def statement(funded, **changes):
    ctx, order, aid, obs, item_id = funded
    now = utcnow()
    return ledger.TrustedStatement(
        **(
            {
                "provider": obs.provider,
                "statement_id": str(uuid4()),
                "window_start": now - timedelta(minutes=1),
                "window_end": now,
                "complete": True,
                "operations": [
                    {
                        "charge_id": obs.charge_id,
                        "kind": "funding",
                        "currency": "NGN",
                        "amount_minor": obs.amount_minor,
                    }
                ],
            }
            | changes
        )
    )


def test_reconciliation_matches_and_replays_immutable_evidence(funded):
    ctx, order, aid, obs, item_id = funded
    value = statement(funded)
    with ctx[0].begin() as db:
        row = ledger.reconcile_statement(db, value)
        ident = row.id
        assert row.report["passed"] and row.report["matched"] == 1
        assert not row.report["custody_or_settlement_confirmed"]
    with ctx[0].begin() as db:
        assert ledger.reconcile_statement(db, value).id == ident
    with pytest.raises(HTTPException):
        with ctx[0].begin() as db:
            ledger.reconcile_statement(db, value.model_copy(update={"operations": []}))
    with pytest.raises(DBAPIError):
        with ctx[0].begin() as db:
            db.execute(
                update(ledger.LedgerReconciliation)
                .where(ledger.LedgerReconciliation.id == ident)
                .values(report={"passed": True})
            )


@pytest.mark.parametrize("kind", ["missing", "extra", "amount"])
def test_reconciliation_keeps_missing_and_mismatched_operations_open(funded, kind):
    ctx, order, aid, obs, item_id = funded
    value = statement(funded)
    if kind == "missing":
        value.operations = []
    elif kind == "extra":
        value.operations.append(
            ledger.StatementOperation(
                charge_id=str(uuid4()), kind="refund", currency="NGN", amount_minor=1
            )
        )
    else:
        value.operations[0].amount_minor += 1
    with ctx[0].begin() as db:
        report = ledger.reconcile_statement(db, value).report
        assert not report["passed"]
        assert report[
            {
                "missing": "missing_statement",
                "extra": "missing_local",
                "amount": "mismatched",
            }[kind]
        ]


def test_owned_proceeds_http_is_private_read_only_and_never_exposes_financial_mutation(
    funded,
):
    from api.modules.commerce.ledger_http import router
    from api.infrastructure.identity.http import current_user
    from api.v1.database.db import get_db

    ctx, order, aid, obs, item_id = funded
    app = FastAPI()
    app.include_router(router)
    with ctx[0]() as db:
        seller = db.get(User, ctx[1])
        buyer = db.get(User, ctx[2])
        app.dependency_overrides[current_user] = lambda: seller

        def session():
            with ctx[0]() as db:
                yield db

        app.dependency_overrides[get_db] = session
        with TestClient(app) as client:
            result = client.get("/api/v1/commerce/proceeds")
            assert (
                result.status_code == 200
                and "no-store" in result.headers["cache-control"]
            )
            assert result.json()["available_minor"] == "0"
            assert not any(
                key in result.text
                for key in [
                    "charge_id",
                    "fingerprint",
                    "provider_fee_minor",
                    "buyer_id",
                ]
            )
            assert (
                client.post(
                    "/api/v1/commerce/proceeds", json={"available_minor": 999999}
                ).status_code
                == 405
            )
            app.dependency_overrides[current_user] = lambda: buyer
            assert client.get("/api/v1/commerce/proceeds").status_code in {403, 404}


def test_same_authority_with_new_command_cannot_move_proceeds_twice(funded):
    ctx, order, aid, obs, item_id = funded
    command = transfer_command(1)
    with ctx[0].begin() as db:
        ledger.transfer(db, ctx[3], item_id, command)
    with pytest.raises(HTTPException):
        with ctx[0].begin() as db:
            ledger.transfer(
                db,
                ctx[3],
                item_id,
                command.model_copy(update={"operation_id": uuid4()}),
            )
    with ctx[0]() as db:
        assert ledger.item_balances(db, item_id)["seller_available"] == 1


def test_pricepal_reads_only_store_buyer_ledger_and_never_counts_payment_as_completion(
    funded,
):
    from api.modules.pricepal.ledger_purchases import LOCAL_LEDGER_PURCHASES as source
    from api.modules.pricepal.purchases import PurchaseScope, load_purchases

    ctx, order, aid, obs, item_id = funded
    with ctx[0]() as db:
        scope = PurchaseScope(store_id=ctx[3], buyer_id=ctx[2])
        assert source.funded_candidates(db, scope) == [aid]
        assert (
            source.funded_candidates(
                db, PurchaseScope(store_id=uuid4(), buyer_id=ctx[2])
            )
            == []
        )
        assert (
            source.funded_candidates(
                db, PurchaseScope(store_id=ctx[3], buyer_id=uuid4())
            )
            == []
        )
        history = load_purchases(db, scope, now=utcnow(), source=source)
        assert (
            not history["purchase_history_available"]
            and history["completed_purchases"] is None
        )
        assert history["unavailable_reason"] == "source_unavailable"


def test_multi_item_promotion_allocates_fulfilment_and_preserves_commission_basis(
    request,
):
    from verification.test_catalog import seeded
    from verification.test_fulfilment import command
    from api.modules.commerce import service, checkout, promotions, fulfilment
    from api.modules.commerce.fulfilment_schemas import Update
    from api.modules.commerce.promotion_schemas import UpdatePromotion

    ctx, saved, _ = request.getfixturevalue("prepared")
    product, variant, unit = seeded((ctx[0], ctx[1], ctx[3]))
    with ctx[0].begin() as db:
        service.put_item(
            db,
            ctx[2],
            body(
                ctx,
                expected_revision=saved["revision"],
                product_id=product,
                variant_id=variant,
                unit_id=unit,
                quantity="1.5",
            ),
        )
        current = fulfilment.read_merchant(db, db.get(User, ctx[1]))
        config = current["terms"]
        config["pickup"]["fee_minor"] = 101
        fulfilment.update(
            db,
            db.get(User, ctx[1]),
            Update(expected_revision=current["revision"], **config),
        )
        promotions.update(
            db,
            db.get(User, ctx[1]),
            UpdatePromotion(expected_revision=0, enabled=True, discount_minor=103),
        )
        cart = service.view(db, ctx[2])
        choice = command(ctx, cart, fee=101, revision=2)
        choice = choice.model_copy(
            update={
                "apply_promotion": True,
                "expected_promotion_revision": 1,
                "expected_discount_minor": 103,
            }
        )
        review = checkout.prepare(db, ctx[2], choice)
        order = orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
    aid = begin(ctx, order)
    observe(ctx, evidence(ctx, aid))
    with ctx[0]() as db:
        items = list(
            db.scalars(
                select(LedgerItem).where(LedgerItem.order_id == UUID(order["id"]))
            )
        )
        assert len(items) == 2 and sum(i.fulfilment_minor for i in items) == 101
        assert (
            sum(i.commission_basis_minor - i.paid_merchandise_minor for i in items)
            == 103
        )
        assert {i.quantity for i in items} == {Decimal("1"), Decimal("1.5")}
        for i in items:
            assert i.commission_minor == (i.commission_basis_minor * 3 + 50) // 100
        assert (
            sum(
                i.paid_merchandise_minor + i.fulfilment_minor + i.buyer_tax_minor
                for i in items
            )
            == db.get(PaymentAttempt, aid).quote["payable_total_minor"]
        )


def test_older_verified_payment_is_unknown_until_receipts_are_journalled(
    scenario, monkeypatch
):
    ctx, order = scenario
    aid = begin(ctx, order)
    obs = evidence(ctx, aid)
    with monkeypatch.context() as patch:
        patch.setattr(ledger, "record_result", lambda *a, **kw: None)
        observe(ctx, obs)
    with ctx[0]() as db:
        result = ledger.merchant_summary(db, db.get(User, ctx[1]))
        assert result["coverage"] == "incomplete" and result["held_minor"] is None
    # Replay migrates only immutable confirmed terms backed by a real stored
    # canonical receipt. It never deducts stock again.
    observe(ctx, obs)
    with ctx[0]() as db:
        assert len(journals(db, order)) == 2
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 9
        assert (
            ledger.merchant_summary(db, db.get(User, ctx[1]))["coverage"]
            == "recorded_confirmed_payments"
        )


def test_pending_and_unknown_attempts_are_not_cash_or_proceeds(scenario):
    ctx, order = scenario
    aid = begin(ctx, order)
    with ctx[0].begin() as db:
        payments.dispatch_result(db, aid, uncertain=True)
    with ctx[0]() as db:
        assert journals(db, order) == []
        summary = ledger.merchant_summary(db, db.get(User, ctx[1]))
        assert summary["held_minor"] == summary["available_minor"] == "0"
        assert not summary["withdrawals_enabled"]


def test_payment_recovery_blocks_release_of_accounting_proceeds(funded):
    ctx, order, aid, obs, item_id = funded
    observe(
        ctx,
        obs.model_copy(
            update={"event_id": str(uuid4()), "outcome": "refunded", "funded_at": None}
        ),
    )
    with pytest.raises(HTTPException):
        with ctx[0].begin() as db:
            ledger.transfer(db, ctx[3], item_id, transfer_command(1))
    with ctx[0]() as db:
        assert ledger.item_balances(db, item_id)["seller_available"] == 0
        assert ledger.merchant_summary(db, db.get(User, ctx[1]))[
            "reconciliation_required"
        ]


def test_closed_statement_window_excludes_inflight_cash_recorded_after_it(
    funded, monkeypatch
):
    from threading import Event

    ctx, order, aid, obs, item_id = funded
    ready = Event()
    original = ledger.cash_observation
    extra = obs.model_copy(
        update={"event_id": str(uuid4()), "charge_id": "late-" + str(uuid4())}
    )

    def signal(db, value, attempt, order, *, now):
        if value.charge_id == extra.charge_id:
            ready.set()
        return original(db, value, attempt, order, now=now)

    monkeypatch.setattr(ledger, "cash_observation", signal)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with ctx[0].begin() as db:
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
                {"scope": "ledger-provider:" + obs.provider},
            )
            pending = pool.submit(observe, ctx, extra)
            assert ready.wait(timeout=5)
            assert not pending.done()
            closed = statement(funded)
            assert ledger.reconcile_statement(db, closed).report["passed"]
        pending.result(timeout=5)
    with ctx[0]() as db:
        later = db.scalar(
            select(LedgerJournal).where(
                LedgerJournal.source_key
                == ledger.source_key(obs.provider, "funding", extra.charge_id)
            )
        )
        assert later.recorded_at >= closed.window_end
        assert ledger.reconcile_statement(db, closed).report["passed"]

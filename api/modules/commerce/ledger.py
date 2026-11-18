"""Local double-entry accounting. No custody, network calls or public mutations.

Positive entries are debits; negative entries are credits. Seller proceeds are
credit balances, separate from provider clearing and unallocated/recovery money.
Only authoritative owning workflows may invoke the internal transfer contract.
"""

import hashlib
import json
from datetime import datetime
from typing import Literal, Annotated
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, model_validator
from sqlalchemy import select, func, text
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.precision import MAX_MONEY, decimal_quantity
from api.modules.catalog.observability import observed
from .allocation import allocate_delivery, cumulative_refund, money
from .ledger_models import (
    LedgerJournal,
    LedgerEntry,
    LedgerItem,
    LedgerReconciliation,
    ACCOUNTS,
    SELLER_ACCOUNTS,
)
from .payment_models import PaymentAttempt, PaymentReceipt
from .order_models import CheckoutOrder
from .service import reject

POLICY = "item-ledger-v1"


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def source_key(provider, kind, external_id):
    return digest([POLICY, provider, kind, external_id])


def post(db, attempt, order, *, kind, key, entries, effective_at, now, provenance=None):
    """Seal a complete journal in the caller's transaction; no commit here."""
    lines = [
        (str(item) if item else None, account, amount)
        for item, account, amount in entries
        if amount
    ]
    # None and UUID entries can coexist; sort using an explicit stable key.
    lines.sort(key=lambda value: (value[0] or "", value[1], value[2]))
    total = sum(amount for _, _, amount in lines if amount > 0)
    money(total)
    if not 2 <= len(lines) <= 5000 or total == 0 or sum(line[2] for line in lines):
        raise ValueError("A complete balanced journal is required")
    if any(
        account not in ACCOUNTS
        or type(amount) is not int
        or not 0 < abs(amount) <= MAX_MONEY
        for _, account, amount in lines
    ):
        raise ValueError("Exact bounded ledger entries required")
    payload = {
        "policy": POLICY,
        "kind": kind,
        "order": str(order.id),
        "attempt": str(attempt.id),
        "provider": attempt.provider,
        "currency": "NGN",
        "entries": lines,
        "provenance": provenance or {},
    }
    fingerprint = digest(payload)
    # A statement closes a recording window under the exclusive provider gate.
    # Assign the recording timestamp only after this shared gate is acquired;
    # delayed in-flight payments cannot backdate into an already closed report.
    db.execute(
        text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:scope,0))"),
        {"scope": "ledger-provider:" + attempt.provider},
    )
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "ledger:" + key},
    )
    old = db.scalar(select(LedgerJournal).where(LedgerJournal.source_key == key))
    if old:
        if old.fingerprint != fingerprint:
            reject("Conflicting ledger operation")
        return old
    journal = LedgerJournal(
        order_id=order.id,
        attempt_id=attempt.id,
        source_key=key,
        fingerprint=fingerprint,
        provenance=provenance or {},
        kind=kind,
        provider=attempt.provider,
        currency="NGN",
        amount_minor=total,
        entry_count=len(lines),
        effective_at=effective_at,
        recorded_at=db.scalar(select(func.clock_timestamp())),
        sealed=False,
    )
    db.add(journal)
    db.flush()
    for ordinal, (item, account, amount) in enumerate(lines, 1):
        db.add(
            LedgerEntry(
                journal_id=journal.id,
                ordinal=ordinal,
                item_id=UUID(item) if item else None,
                account=account,
                amount_minor=amount,
            )
        )
    db.flush()
    journal.sealed = True
    db.flush()
    return journal


def cash_observation(db, obs, attempt, order, *, now):
    """Record each canonical charge once, including refund-before-capture.

    Contradictory receipt amounts stay reconciliation exceptions; they must not
    overwrite the first cash fact or manufacture a second physical payment.
    Unsupported currency/zero observations remain in C-02 recovery, not NGN cash.
    """
    if obs.outcome == "failed" or obs.currency != "NGN" or obs.amount_minor <= 0:
        return None
    kind = "funding" if obs.outcome == "captured" else "refund"
    key = source_key(obs.provider, kind, obs.charge_id)
    old = db.scalar(select(LedgerJournal).where(LedgerJournal.source_key == key))
    if old:
        return old
    amount = obs.amount_minor if kind == "funding" else -obs.amount_minor
    return post(
        db,
        attempt,
        order,
        kind=kind,
        key=key,
        entries=[
            (None, "provider_clearing", amount),
            (None, "provider_unallocated", -amount),
        ],
        effective_at=obs.funded_at if kind == "funding" else now,
        now=now,
        provenance={"charge_id": obs.charge_id},
    )


def allocate_paid(db, attempt, order, *, now):
    settled = attempt.settled_terms
    if not settled or attempt.state != "confirmed" or order.status != "paid":
        return None
    key = source_key(attempt.provider, "sale_allocation", settled["charge_id"])
    old = db.scalar(select(LedgerJournal).where(LedgerJournal.source_key == key))
    if old:
        if old.attempt_id != attempt.id:
            reject("Charge already allocated to another order")
        return old
    funding = db.scalar(
        select(LedgerJournal).where(
            LedgerJournal.source_key
            == source_key(attempt.provider, "funding", settled["charge_id"])
        )
    )
    total = settled["payable_total_minor"]
    if not funding or funding.attempt_id != attempt.id or funding.amount_minor != total:
        reject("Canonical funding is required before allocating proceeds")
    if db.scalar(select(LedgerItem.id).where(LedgerItem.order_id == order.id).limit(1)):
        reject("Order already has financial allocations")
    frozen = {line["key"]: line for line in order.snapshot["items"]}
    terms = {line["line_key"]: line for line in settled["items"]}
    if frozen.keys() != terms.keys():
        raise ValueError("Paid allocation scope mismatch")
    delivery = allocate_delivery(
        order.snapshot["fulfilment_fee_minor"],
        {
            key: line.get("agreed_total_minor", line["total_minor"])
            for key, line in frozen.items()
        },
    )
    entries = [(None, "provider_unallocated", total)]
    for key in sorted(frozen):
        line, financial = frozen[key], terms[key]
        item = LedgerItem(
            order_id=order.id,
            attempt_id=attempt.id,
            line_key=UUID(key),
            quantity=decimal_quantity(line["quantity"]),
            terms={
                "policy": POLICY,
                "selection": line,
                "fulfilment_method": order.snapshot["fulfilment"]["method"],
                "currency": "NGN",
                "commission_locked_at": settled["commission_locked_at"],
            },
            commission_basis_minor=financial["commission_basis_minor"],
            paid_merchandise_minor=line["total_minor"],
            commission_minor=financial["commission_minor"],
            provider_fee_minor=financial["provider_fee_minor"],
            buyer_tax_minor=financial["buyer_tax_minor"],
            seller_tax_minor=financial["seller_tax_minor"],
            fulfilment_minor=delivery[key],
            seller_net_minor=financial["net_merchandise_minor"],
            created_at=now,
        )
        db.add(item)
        db.flush()
        for account, amount in [
            ("seller_held", item.seller_net_minor),
            ("commission_pending", item.commission_minor),
            ("provider_fees_payable", item.provider_fee_minor),
            ("taxes_payable", item.buyer_tax_minor + item.seller_tax_minor),
            ("fulfilment_pending", item.fulfilment_minor),
        ]:
            if amount:
                entries.append((item.id, account, -amount))
    return post(
        db,
        attempt,
        order,
        kind="sale_allocation",
        key=key_for_allocation(attempt),
        entries=entries,
        effective_at=datetime.fromisoformat(settled["commission_locked_at"]),
        now=now,
        provenance={"charge_id": settled["charge_id"]},
    )


def key_for_allocation(attempt):
    return source_key(
        attempt.provider, "sale_allocation", attempt.settled_terms["charge_id"]
    )


@observed("ledger.record")
def record_result(db, obs, *, now):
    attempt = db.scalar(
        select(PaymentAttempt).where(
            PaymentAttempt.provider == obs.provider,
            PaymentAttempt.reference == obs.reference,
        )
    )
    if not attempt:
        reject("Unknown payment reference", 404)
    order = db.get(CheckoutOrder, attempt.order_id)
    cash_observation(db, obs, attempt, order, now=now)
    if attempt.state == "confirmed":
        funding_key = source_key(
            attempt.provider, "funding", attempt.settled_terms["charge_id"]
        )
        if not db.scalar(
            select(LedgerJournal.id).where(LedgerJournal.source_key == funding_key)
        ):
            # Replayed older verified payments gain coverage only from persisted
            # matching receipts and immutable authoritative funding terms.
            from types import SimpleNamespace

            receipt = db.scalar(
                select(PaymentReceipt)
                .where(
                    PaymentReceipt.attempt_id == attempt.id,
                    PaymentReceipt.charge_id == attempt.settled_terms["charge_id"],
                    PaymentReceipt.outcome == "captured",
                    PaymentReceipt.currency == "NGN",
                    PaymentReceipt.amount_minor
                    == attempt.settled_terms["payable_total_minor"],
                )
                .order_by(PaymentReceipt.received_at, PaymentReceipt.id)
                .limit(1)
            )
            if not receipt:
                return
            cash_observation(
                db,
                SimpleNamespace(
                    outcome="captured",
                    currency="NGN",
                    provider=receipt.provider,
                    charge_id=receipt.charge_id,
                    amount_minor=receipt.amount_minor,
                    funded_at=datetime.fromisoformat(
                        attempt.settled_terms["commission_locked_at"]
                    ),
                ),
                attempt,
                order,
                now=now,
            )
        allocate_paid(db, attempt, order, now=now)


class ProceedsTransfer(BaseModel):
    """Internal owning-workflow command, never buyer/merchant HTTP input.

    T-03/T-04 must first persist and authorize the referenced receipt, deadline,
    dispute or payout fact. This component validates conservation, not that policy.
    """

    model_config = ConfigDict(extra="forbid")
    operation_id: UUID
    authority_id: str = Field(min_length=1, max_length=100)
    authority_kind: Literal[
        "receipt_confirmed",
        "release_deadline",
        "dispute_opened",
        "dispute_resolved",
        "payout_requested",
        "payout_failed",
    ]
    source: Literal[
        "seller_held", "seller_disputed", "seller_available", "seller_processing"
    ]
    target: Literal[
        "seller_held", "seller_disputed", "seller_available", "seller_processing"
    ]
    amount_minor: Annotated[int, Field(strict=True, gt=0, le=MAX_MONEY)]

    @model_validator(mode="after")
    def transition(self):
        rules = {
            ("seller_held", "seller_available"): {
                "receipt_confirmed",
                "release_deadline",
            },
            ("seller_held", "seller_disputed"): {"dispute_opened"},
            ("seller_available", "seller_disputed"): {"dispute_opened"},
            ("seller_disputed", "seller_held"): {"dispute_resolved"},
            ("seller_disputed", "seller_available"): {"dispute_resolved"},
            ("seller_available", "seller_processing"): {"payout_requested"},
            ("seller_processing", "seller_available"): {"payout_failed"},
        }
        if self.authority_kind not in rules.get((self.source, self.target), set()):
            raise ValueError("Invalid proceeds/authority transition")
        return self


def item_balances(db, item_id):
    rows = db.execute(
        select(LedgerEntry.account, func.sum(LedgerEntry.amount_minor))
        .where(LedgerEntry.item_id == item_id, LedgerEntry.account.in_(SELLER_ACCOUNTS))
        .group_by(LedgerEntry.account)
    )
    result = dict.fromkeys(SELLER_ACCOUNTS, 0)
    for account, amount in rows:
        result[account] = -int(amount)
    return result


@observed("ledger.transfer")
def transfer(db, store_id, item_id, command: ProceedsTransfer, *, now=None):
    """Reclassify only; no provider request or eligibility bypass is exposed."""
    now = now or utcnow()
    stub = db.scalar(
        select(LedgerItem)
        .join(CheckoutOrder, CheckoutOrder.id == LedgerItem.order_id)
        .where(LedgerItem.id == item_id, CheckoutOrder.store_id == store_id)
    )
    if not stub:
        reject("Financial item unavailable", 404)
    # Match payment coordination's order lock before taking the item lock.
    # A concurrent recovery cannot appear between eligibility and posting.
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == stub.order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not order:
        reject("Financial order unavailable", 404)
    item = db.scalar(
        select(LedgerItem).where(LedgerItem.id == item_id).with_for_update()
    )
    attempt = db.get(PaymentAttempt, item.attempt_id, populate_existing=True)
    key = source_key("internal", "proceeds_transfer", str(command.operation_id))
    previous = db.scalar(select(LedgerJournal).where(LedgerJournal.source_key == key))
    if not previous and command.target in {"seller_available", "seller_processing"}:
        from .payment_models import PaymentRecovery

        unresolved = db.scalar(
            select(PaymentRecovery.attempt_id)
            .join(PaymentAttempt, PaymentAttempt.id == PaymentRecovery.attempt_id)
            .where(PaymentAttempt.order_id == order.id, PaymentRecovery.state == "open")
            .limit(1)
        )
        if order.status != "paid" or attempt.state != "confirmed" or unresolved:
            reject("Resolve the payment recovery before making proceeds available")
    if not previous and db.scalar(
        select(LedgerJournal.id)
        .join(LedgerEntry, LedgerEntry.journal_id == LedgerJournal.id)
        .where(
            LedgerEntry.item_id == item.id,
            LedgerJournal.kind == "proceeds_transfer",
            LedgerJournal.provenance["authority_kind"].astext == command.authority_kind,
            LedgerJournal.provenance["authority_id"].astext == command.authority_id,
        )
        .limit(1)
    ):
        reject("This authoritative proceeds event was already applied")
    from .refund_execution import reserved as refund_reserved
    if (
        not previous
        and item_balances(db, item.id)[command.source] - refund_reserved(db,item.id,command.source) < command.amount_minor
    ):
        reject("Insufficient proceeds in the selected state")
    return post(
        db,
        attempt,
        order,
        kind="proceeds_transfer",
        key=key,
        entries=[
            (item.id, command.source, command.amount_minor),
            (item.id, command.target, -command.amount_minor),
        ],
        effective_at=now,
        now=now,
        provenance=command.model_dump(mode="json"),
    )


def refund_entitlements(item, *, refunded_quantity, seller_fault_quantity):
    """Cumulative mathematical basis only; T-05 owns locked durable refund workflow.

    Subtract previously committed cumulative entitlements, never round each
    request independently. Provider-fee/tax refunds and shipping are not inferred.
    """
    return cumulative_refund(
        paid_merchandise_minor=item.paid_merchandise_minor,
        original_commission_minor=item.commission_minor,
        allocated_delivery_minor=item.fulfilment_minor
        if item.terms.get("fulfilment_method") == "delivery"
        else 0,
        purchased_quantity=str(item.quantity),
        refunded_quantity=refunded_quantity,
        seller_fault_quantity=seller_fault_quantity,
    )


class StatementOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    charge_id: str = Field(min_length=1, max_length=100)
    kind: Literal["funding", "refund"]
    amount_minor: Annotated[int, Field(strict=True, gt=0, le=MAX_MONEY)]
    currency: Literal["NGN"]


class TrustedStatement(BaseModel):
    """Verified adapter input, normalized to this declared local recording window.

    Not a claim of bank settlement, custody or arbitrary calendar completeness.
    A provider adapter must supply complete coverage; no public import endpoint.
    """

    model_config = ConfigDict(extra="forbid")
    provider: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,59}$")
    statement_id: str = Field(min_length=1, max_length=100)
    window_start: AwareDatetime
    window_end: AwareDatetime
    complete: Annotated[bool, Field(strict=True)]
    operations: list[StatementOperation] = Field(max_length=1000)

    @model_validator(mode="after")
    def scope(self):
        if not self.complete or not self.window_start < self.window_end:
            raise ValueError("A complete nonempty reconciliation window is required")
        keys = [(op.kind, op.charge_id) for op in self.operations]
        if len(keys) != len(set(keys)):
            raise ValueError("Canonical statement operations must be unique")
        return self


@observed("ledger.reconcile")
def reconcile_statement(db, statement: TrustedStatement, *, now=None):
    """Store immutable evidence; never repair journals or move funds implicitly."""
    now = now or utcnow()
    if statement.window_end > now:
        raise ValueError("A future window cannot establish complete reconciliation")
    payload = statement.model_dump(mode="json")
    payload["operations"] = sorted(
        payload["operations"], key=lambda op: (op["kind"], op["charge_id"])
    )
    fingerprint = digest(payload)
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {
            "scope": "ledger-statement:"
            + digest([statement.provider, statement.statement_id])
        },
    )
    old = db.scalar(
        select(LedgerReconciliation).where(
            LedgerReconciliation.provider == statement.provider,
            LedgerReconciliation.statement_id == statement.statement_id,
        )
    )
    if old:
        if old.fingerprint != fingerprint:
            reject("Conflicting reconciliation statement")
        return old
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "ledger-provider:" + statement.provider},
    )
    rows = list(
        db.scalars(
            select(LedgerJournal)
            .where(
                LedgerJournal.provider == statement.provider,
                LedgerJournal.kind.in_(["funding", "refund"]),
                LedgerJournal.recorded_at >= statement.window_start,
                LedgerJournal.recorded_at < statement.window_end,
            )
            .order_by(LedgerJournal.recorded_at, LedgerJournal.id)
            .limit(1001)
        )
    )
    declared = {
        source_key(statement.provider, op.kind, op.charge_id): op
        for op in statement.operations
    }
    local = {row.source_key: row for row in rows}
    missing = sorted(set(declared) - set(local))
    extra = sorted(set(local) - set(declared))
    mismatched = sorted(
        key
        for key in declared.keys() & local.keys()
        if local[key].amount_minor != declared[key].amount_minor
        or local[key].currency != declared[key].currency
    )
    report = {
        "policy": POLICY,
        "scope": "canonical_cash_operations_in_local_recording_window",
        "complete": len(rows) <= 1000,
        "matched": len(declared.keys() & local.keys()) - len(mismatched),
        "missing_local": missing,
        "missing_statement": extra,
        "mismatched": mismatched,
        "passed": len(rows) <= 1000 and not (missing or extra or mismatched),
        "custody_or_settlement_confirmed": False,
    }
    result = LedgerReconciliation(
        provider=statement.provider,
        statement_id=statement.statement_id,
        fingerprint=fingerprint,
        window_start=statement.window_start,
        window_end=statement.window_end,
        report=report,
        created_at=now,
    )
    db.add(result)
    db.flush()
    return result


def observation_issues(db, order_id, *, limit=1000):
    """Bounded diagnostic, not provider acceptance or a mutation workflow."""
    rows = list(
        db.scalars(
            select(PaymentReceipt)
            .join(PaymentAttempt, PaymentAttempt.id == PaymentReceipt.attempt_id)
            .where(
                PaymentAttempt.order_id == order_id,
                PaymentReceipt.outcome.in_(["captured", "refunded"]),
            )
            .order_by(PaymentReceipt.received_at, PaymentReceipt.id)
            .limit(limit + 1)
        )
    )
    seen, issues = {}, []
    for receipt in rows[:limit]:
        kind = "funding" if receipt.outcome == "captured" else "refund"
        key = source_key(receipt.provider, kind, receipt.charge_id)
        fact = (receipt.currency, receipt.amount_minor)
        if key in seen and seen[key] != fact:
            issues.append({"key": key, "reason": "contradictory_receipts"})
        seen[key] = fact
        journal = db.scalar(
            select(LedgerJournal).where(LedgerJournal.source_key == key)
        )
        if not journal:
            issues.append({"key": key, "reason": "unrecorded_or_unsupported_cash"})
        elif (journal.currency, journal.amount_minor) != fact:
            issues.append({"key": key, "reason": "receipt_journal_mismatch"})
    return {
        "complete": len(rows) <= limit,
        "issues": issues,
        "passed": len(rows) <= limit and not issues,
    }


def merchant_summary(db, user):
    """Owned accounting read only. No withdrawal authority or invented old balance."""
    from .fulfilment import merchant_store
    from .payment_models import PaymentRecovery

    from .payouts import unresolved_store

    store = merchant_store(db, user)
    from .seller_obligations import assess

    obligations = assess(db, store.id, user.id)
    rows = db.execute(
        select(LedgerEntry.account, func.sum(LedgerEntry.amount_minor))
        .join(LedgerJournal, LedgerJournal.id == LedgerEntry.journal_id)
        .join(CheckoutOrder, CheckoutOrder.id == LedgerJournal.order_id)
        .where(
            CheckoutOrder.store_id == store.id, LedgerEntry.account.in_(SELLER_ACCOUNTS)
        )
        .group_by(LedgerEntry.account)
    )
    balances = dict.fromkeys(SELLER_ACCOUNTS, 0)
    for account, amount in rows:
        balances[account] = -int(amount)
    missing = db.scalar(
        select(func.count())
        .select_from(PaymentAttempt)
        .join(CheckoutOrder, CheckoutOrder.id == PaymentAttempt.order_id)
        .where(
            CheckoutOrder.store_id == store.id,
            PaymentAttempt.state == "confirmed",
            ~select(LedgerItem.id)
            .where(LedgerItem.attempt_id == PaymentAttempt.id)
            .exists(),
        )
    )
    recoveries = db.scalar(
        select(func.count())
        .select_from(PaymentRecovery)
        .join(PaymentAttempt, PaymentAttempt.id == PaymentRecovery.attempt_id)
        .join(CheckoutOrder, CheckoutOrder.id == PaymentAttempt.order_id)
        .where(CheckoutOrder.store_id == store.id, PaymentRecovery.state == "open")
    )
    return {
        "store_name": store.store_name,
        **obligations,
        "currency": "NGN",
        "amount_unit": "kobo_decimal_string",
        "policy": POLICY,
        "coverage": "incomplete" if missing else "recorded_confirmed_payments",
        "held_minor": str(balances["seller_held"]) if not missing else None,
        "disputed_minor": str(balances["seller_disputed"]) if not missing else None,
        "available_minor": str(balances["seller_available"]) if not missing else None,
        "processing_minor": str(balances["seller_processing"]) if not missing else None,
        "reconciliation_required": bool(
            recoveries
            or missing
            or unresolved_store(db, store.id)
            or any(v < 0 for v in balances.values())
        ),
        "withdrawals_enabled": False,
        "custody_provider_verified": False,
        "message": "Accounting records of proceeds only. Live release and withdrawals are not enabled.",
    }

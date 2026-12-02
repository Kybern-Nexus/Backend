"""Provider-neutral refund fencing, exact funding and verified settlement."""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.modules.catalog.precision import MAX_MONEY

from . import ledger, refund_bank, refund_plans
from .after_sales_models import (
    RefundBank,
    RefundOperation,
    RefundReceipt,
)
from .ledger_models import LedgerEntry, LedgerItem
from .order_models import CheckoutOrder
from .payment_models import PaymentAttempt
from .service import reject

ADAPTERS = {}
NAMESPACE = UUID("90bcaf94-798e-4f42-b435-d443cbbe6d1b")
ACTIVE = {
    "prepared",
    "awaiting_confirmation",
    "submitting",
    "unknown",
    "pending",
    "needs_review",
    "succeeded",
    "failed",
}
FUND_ACCOUNTS = {
    "seller_held",
    "seller_available",
    "seller_disputed",
    "commission_pending",
    "fulfilment_pending",
    "taxes_payable",
    "provider_fees_payable",
}


class Funding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID
    account: Literal[
        "seller_held",
        "seller_available",
        "seller_disputed",
        "commission_pending",
        "fulfilment_pending",
        "taxes_payable",
        "provider_fees_payable",
    ]
    amount_minor: int = Field(strict=True, gt=0, le=MAX_MONEY)


class Quote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    currency: Literal["NGN"]
    source_version: UUID
    amount_minor: int = Field(strict=True, gt=0, le=MAX_MONEY)
    fee_minor: int = Field(strict=True, ge=0, le=MAX_MONEY)
    buyer_withdrawal_fee_minor: int = Field(default=0, strict=True, ge=0, le=MAX_MONEY)
    confirmation_required: bool = Field(default=False, strict=True)
    funding: list[Funding] = Field(min_length=1, max_length=700)
    provider_fees_refundable: bool = Field(strict=True)
    expires_at: AwareDatetime
    evidence_reference: str = Field(min_length=1, max_length=200)


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    currency: Literal["NGN"]
    reference: str = Field(min_length=1, max_length=80)
    event_id: str = Field(min_length=1, max_length=200)
    external_operation_id: str = Field(min_length=1, max_length=100)
    outcome: Literal["pending", "succeeded", "failed"]
    amount_minor: int = Field(strict=True, gt=0, le=MAX_MONEY)
    bank_net_minor: int = Field(strict=True, ge=0, le=MAX_MONEY)
    beneficiary_digest: str = Field(min_length=64, max_length=64)
    observed_at: AwareDatetime


@dataclass(frozen=True)
class Submission:
    provider: str
    reference: str
    amount_minor: int
    fee_minor: int
    beneficiary_token: str = field(repr=False)
    buyer_withdrawal_fee_minor: int = 0


class Adapter(Protocol):
    provider: str

    async def quote(self, plan: dict, reference: str) -> Quote: ...
    async def submit(self, request: Submission) -> Result: ...
    async def lookup(self, reference: str) -> Result | None: ...


def enqueue(db, order_id, nonce):
    key = uuid5(UUID(str(nonce)), "refund-prepare:" + str(order_id))
    if not db.get(OutboxEvent, key):
        jobs.enqueue(
            db, "commerce.refund.prepare", {"order_id": order_id}, event_id=key
        )


def locked(db, operation_id):
    stub = db.get(RefundOperation, operation_id)
    if not stub:
        reject("Refund processing unavailable", 404)
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == stub.order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    row = db.scalar(
        select(RefundOperation)
        .where(RefundOperation.id == operation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return order, row


def balance(db, item_id, account):
    return -int(
        db.scalar(
            select(func.coalesce(func.sum(LedgerEntry.amount_minor), 0)).where(
                LedgerEntry.item_id == item_id, LedgerEntry.account == account
            )
        )
        or 0
    )


def reserved(db, item_id, account, *, excluding=None, excluding_wallet=None):
    total = 0
    item = db.get(LedgerItem, item_id)
    if not item:
        return 0
    from api.modules.buyer_wallet.models import WalletRefund
    for wallet_refund in db.scalars(select(WalletRefund).where(WalletRefund.order_id == item.order_id)):
        if wallet_refund.id == excluding_wallet:
            continue
        if any(line['item_id'] == str(item_id) for line in wallet_refund.plan['items']):
            # Wallet receipts are not the historical bank-settlement journal.
            # Keep the source encumbered until its separate accounting bridge
            # and any outstanding original fee are reconciled.
            return max(0, balance(db, item_id, account))
    for row in db.scalars(
        select(RefundOperation).where(
            RefundOperation.order_id == item.order_id,
            RefundOperation.state.in_(
                {
                    "awaiting_confirmation",
                    "prepared",
                    "submitting",
                    "unknown",
                    "pending",
                    "needs_review",
                    "failed",
                }
            ),
        )
    ):
        if row.id == excluding:
            continue
        from .after_sales_models import AfterSaleSettlement

        if db.scalar(
            select(AfterSaleSettlement.id)
            .where(AfterSaleSettlement.operation_id == row.id)
            .limit(1)
        ):
            continue
        total += sum(
            f["amount_minor"]
            for f in row.funding
            if f["item_id"] == str(item_id) and f["account"] == account
        )
    return total


def validate_funding(db, plan, quote, *, excluding=None):
    if plan.get("deductions_minor"):
        reject("Fee-bearing refunds require the buyer-wallet consent and provider contract", 503)
    if quote.buyer_withdrawal_fee_minor >= quote.amount_minor:
        reject("Withdrawal costs must leave a positive bank refund")
    if quote.amount_minor + quote.fee_minor > MAX_MONEY:
        reject("Refund and costs exceed the supported amount")
    if (
        quote.source_version != UUID(plan["version"])
        or quote.amount_minor != plan["amount_minor"]
        or sum(f.amount_minor for f in quote.funding)
        != quote.amount_minor + quote.fee_minor
    ):
        reject("The verified refund quote does not match the current obligation")
    lines = {i["item_id"]: i for i in plan["items"]}
    seen = set()
    per = {k: {} for k in lines}
    for f in quote.funding:
        key = (str(f.item_id), f.account)
        if key in seen or key[0] not in lines:
            reject("Refund funding must name each paid source once")
        seen.add(key)
        per[key[0]][f.account] = f.amount_minor
        if f.account == "provider_fees_payable" and not quote.provider_fees_refundable:
            reject("Non-refundable provider costs must be borne by the merchant")
        if f.amount_minor > balance(db, f.item_id, f.account) - reserved(
            db, f.item_id, f.account, excluding=excluding
        ):
            reject(
                "Refund needs verified merchant funding; available proceeds cannot cover it"
            )
        if f.account == "seller_disputed":
            if plan["source_kind"] != "dispute":
                reject("Another case’s held proceeds cannot fund this refund")
            from .dispute_models import DisputeItem

            held = db.get(DisputeItem, (UUID(plan["source_id"]), f.item_id))
            if not held or f.amount_minor > held.held_minor:
                reject("Refund funding exceeds this case’s hold")
    for ident, line in lines.items():
        funds = per[ident]
        if funds.get("commission_pending", 0) != line["commission_reversal_minor"]:
            reject("Commission must reverse exactly on the refunded basis")
        if funds.get("fulfilment_pending", 0) != line["delivery_minor"]:
            reject("Delivery refund must match its original allocation")
        # Buyer tax is returned in full for the approved quantity. No silent buyer fee.
        if (
            funds.get("taxes_payable", 0)
            > line["buyer_tax_minor"] + line["seller_tax_reversal_cap"]
            or funds.get("provider_fees_payable", 0) > line["provider_fee_reversal_cap"]
        ):
            reject(
                "Refund funding cannot consume another quantity’s tax or provider fees"
            )
        if funds.get("taxes_payable", 0) < line["buyer_tax_minor"]:
            reject("The buyer’s paid tax refund needs verified funding")
        if sum(funds.values()) < line["amount_minor"]:
            reject("Every item refund needs complete verified funding")


def prepare(db, order_id, bank_id, kind, source_id, quote, client_id, *, now=None):
    now = now or utcnow()
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not order:
        reject("Refund order unavailable", 404)
    bank = db.get(RefundBank, bank_id)
    if (
        not bank
        or bank.order_id != order.id
        or bank.buyer_id != order.buyer_id
        or bank.state != "confirmed"
        or now >= bank.expires_at
    ):
        reject("A current explicitly confirmed refund account is required")
    profile = refund_bank.provider(db, order)
    if refund_bank.latest(db, order.id, order.buyer_id).id != bank.id:
        reject("Review the latest refund account before preparing this payment")
    if profile != quote.provider or bank.provider != profile:
        reject("Refund and beneficiary must use the paid custody profile")
    hashed = ledger.digest(
        {
            "kind": kind,
            "source_id": str(source_id),
            "bank_id": str(bank.id),
            "quote": quote.model_dump(mode="json"),
        }
    )
    old = db.scalar(
        select(RefundOperation).where(
            RefundOperation.order_id == order.id, RefundOperation.client_id == client_id
        )
    )
    if old:
        if old.fingerprint != hashed:
            reject("This refund preparation command changed")
        return dto(old)
    existing = db.scalar(
        select(RefundOperation).where(
            RefundOperation.source_kind == kind,
            RefundOperation.source_id == source_id,
            RefundOperation.state.in_(ACTIVE),
        )
    )
    if existing:
        return dto(existing)
    if kind == "dispute":
        from .dispute_models import DisputeCase
        from .returns import materialize

        materialize(db, db.get(DisputeCase, source_id), now=now)
    plan = refund_plans.scope(db, order, kind, source_id, now=now)
    if (
        not plan["eligible"]
        or plan["amount_minor"] is None
        or plan["amount_minor"] <= 0
    ):
        reject("Refund prerequisites are not satisfied")
    if not now < quote.expires_at <= now + timedelta(minutes=15):
        reject("A current bounded provider quote is required")
    validate_funding(db, plan, quote)
    row = RefundOperation(
        id=uuid4(),
        order_id=order.id,
        buyer_id=order.buyer_id,
        client_id=client_id,
        fingerprint=hashed,
        source_kind=kind,
        source_id=source_id,
        provider=profile,
        reference="RF-" + uuid4().hex[:12].upper(),
        bank_id=bank.id,
        plan=plan,
        funding=[i.model_dump(mode="json") for i in quote.funding],
        amount_minor=quote.amount_minor,
        fee_minor=quote.fee_minor,
        buyer_withdrawal_fee_minor=quote.buyer_withdrawal_fee_minor,
        buyer_confirmation_required=quote.confirmation_required or quote.buyer_withdrawal_fee_minor > 0,
        state="awaiting_confirmation" if quote.confirmation_required or quote.buyer_withdrawal_fee_minor else "prepared",
        created_at=now,
        expires_at=min(quote.expires_at, bank.expires_at),
    )
    db.add(row)
    db.flush()
    if row.state == "prepared":
        jobs.enqueue(db, "commerce.refund.execute", {"refund_id": row.id})
    else:
        jobs.schedule(db, "commerce.refund.prepare", {"order_id": order.id}, row.expires_at)
    return dto(row)


def dto(row):
    return {
        "reference": row.reference,
        "state": row.state,
        "amount_minor": row.amount_minor,
        "fee_minor": row.fee_minor,
        "buyer_receives_minor": row.amount_minor - row.buyer_withdrawal_fee_minor,
        "buyer_withdrawal_fee_minor": row.buyer_withdrawal_fee_minor,
        "confirmation_required": row.state == "awaiting_confirmation",
        "quote_version": row.fingerprint,
        "quote_expires_at": row.expires_at,
        "quote_expired": utcnow() >= row.expires_at,
        "bank_resolution_id": str(row.bank_id),
        "source_kind": row.source_kind,
        "source_id": str(row.source_id),
        "created_at": row.created_at,
        "refund_completed": row.bank_paid_at is not None,
        "bank_net_confirmed_minor": row.bank_net_minor,
        "reconciliation_required": row.state in {"unknown", "needs_review"},
        "items": row.plan["items"],
    }


def claim(db, ident, *, now=None):
    now = now or utcnow()
    order, row = locked(db, ident)
    if row.state != "prepared":
        return None
    if row.buyer_confirmation_required and (not row.buyer_fee_confirmed_at or not row.buyer_fee_confirmation_id):
        reject("Confirm the current withdrawal fee before execution")
    current = refund_plans.scope(db, order, row.source_kind, row.source_id, now=now)
    latest_bank = refund_bank.latest(db, order.id, order.buyer_id)
    if (
        not latest_bank
        or latest_bank.id != row.bank_id
        or now >= row.expires_at
        or not current["eligible"]
        or current["version"] != row.plan["version"]
    ):
        row.state = "cancelled"
        db.flush()
        enqueue(db, order.id, row.id)
        return None
    # Reservation and funding are checked again immediately before the submit fence.
    quote = Quote(
        provider=row.provider,
        currency="NGN",
        source_version=UUID(row.plan["version"]),
        amount_minor=row.amount_minor,
        fee_minor=row.fee_minor,
        buyer_withdrawal_fee_minor=row.buyer_withdrawal_fee_minor,
        confirmation_required=row.buyer_confirmation_required,
        funding=row.funding,
        provider_fees_refundable=any(
            f["account"] == "provider_fees_payable" for f in row.funding
        ),
        expires_at=row.expires_at,
        evidence_reference="durable-verified-quote",
    )
    validate_funding(db, current, quote, excluding=row.id)
    row.state = "submitting"
    row.submitted_at = now
    db.flush()
    jobs.schedule(
        db,
        "commerce.refund.recover",
        {"refund_id": row.id},
        now + timedelta(seconds=30),
    )
    token = refund_bank.secret(db.get(RefundBank, row.bank_id))["beneficiary_token"]
    return Submission(
        row.provider, row.reference, row.amount_minor, row.fee_minor, token, row.buyer_withdrawal_fee_minor
    )


def settlement(db, order, row, fact, now):
    from .after_sales_settlement import record

    attempt = db.scalar(
        select(PaymentAttempt).where(
            PaymentAttempt.order_id == order.id,
            PaymentAttempt.provider == row.provider,
            PaymentAttempt.state == "confirmed",
        )
    )
    if not attempt:
        reject("Refund payment allocation needs reconciliation")
    entries = [
        (UUID(f["item_id"]), f["account"], f["amount_minor"]) for f in row.funding
    ]
    entries.append((None, "provider_clearing", -(row.amount_minor + row.fee_minor)))
    journal = ledger.post(
        db,
        attempt,
        order,
        kind="refund",
        key=ledger.source_key(row.provider, "item_refund", fact.external_operation_id),
        entries=entries,
        effective_at=fact.observed_at,
        now=now,
        provenance={
            "refund_id": str(row.id),
            "refund_reference": row.reference,
            "source_kind": row.source_kind,
            "source_id": str(row.source_id),
            "bank_net_minor": fact.bank_net_minor,
            "buyer_withdrawal_fee_minor": row.buyer_withdrawal_fee_minor,
            "buyer_fee_confirmed_at": row.buyer_fee_confirmed_at.isoformat() if row.buyer_fee_confirmed_at else None,
        },
    )
    for line in row.plan["items"]:
        record(
            db,
            order,
            row.source_kind,
            row.source_id,
            line,
            operation=row,
            journal=journal,
            now=now,
        )


def observe(db, ident, fact, *, now=None):
    now = now or utcnow()
    order, row = locked(db, ident)
    hashed = ledger.digest(fact.model_dump(mode="json"))
    old = db.scalar(
        select(RefundReceipt).where(
            RefundReceipt.provider == fact.provider,
            RefundReceipt.event_id == fact.event_id,
        )
    )
    if old:
        if old.operation_id != row.id or old.fingerprint != hashed:
            reject("Conflicting refund evidence")
        return dto(row)
    bank = db.get(RefundBank, row.bank_id)
    token = refund_bank.secret(bank)["beneficiary_token"]
    valid = (
        fact.provider == row.provider
        and fact.reference == row.reference
        and fact.amount_minor == row.amount_minor
        and fact.beneficiary_digest == ledger.digest(token)
        and row.submitted_at is not None
        and row.submitted_at <= fact.observed_at <= now
        and (not row.last_observed_at or fact.observed_at >= row.last_observed_at)
        and (
            not row.external_operation_id
            or fact.external_operation_id == row.external_operation_id
        )
    )
    if fact.outcome == "succeeded":
        valid = valid and fact.bank_net_minor == row.amount_minor - row.buyer_withdrawal_fee_minor
        if row.buyer_confirmation_required:
            valid = valid and row.buyer_fee_confirmed_at is not None and row.buyer_fee_confirmation_id is not None
    else:
        valid = valid and fact.bank_net_minor == 0
    other = db.scalar(
        select(RefundOperation.id).where(
            RefundOperation.provider == fact.provider,
            RefundOperation.external_operation_id == fact.external_operation_id,
            RefundOperation.id != row.id,
        )
    )
    if other:
        valid = False
    if (
        fact.outcome == "pending"
        and row.state in {"succeeded", "failed"}
        and fact.provider == row.provider
        and fact.reference == row.reference
        and fact.amount_minor == row.amount_minor
        and fact.external_operation_id == row.external_operation_id
        and fact.beneficiary_digest == ledger.digest(token)
    ) or (row.state == "cancelled" and fact.outcome == "failed" and valid):
        db.add(
            RefundReceipt(
                operation_id=row.id,
                provider=fact.provider,
                event_id=fact.event_id,
                fingerprint=hashed,
                outcome="stale",
                observed_at=fact.observed_at,
            )
        )
        db.flush()
        return dto(row)
    terminal = row.state in {"succeeded", "failed", "needs_review", "cancelled"}
    if terminal and not (row.state == fact.outcome and valid):
        valid = False
    db.add(
        RefundReceipt(
            operation_id=row.id,
            provider=fact.provider,
            event_id=fact.event_id,
            fingerprint=hashed,
            outcome=fact.outcome if valid else "conflict",
            observed_at=fact.observed_at,
        )
    )
    if not valid:
        if row.state == "cancelled":
            replacement = db.scalar(
                select(RefundOperation)
                .where(
                    RefundOperation.source_kind == row.source_kind,
                    RefundOperation.source_id == row.source_id,
                    RefundOperation.id != row.id,
                    RefundOperation.state != "cancelled",
                )
                .with_for_update()
            )
            if replacement:
                replacement.state = "needs_review"
                db.flush()
                return {**dto(row), "reconciliation_required": True}
        row.state = "needs_review"
        db.flush()
        return dto(row)
    if row.state == fact.outcome:
        return dto(row)
    if fact.outcome == "succeeded":
        row.bank_paid_at = fact.observed_at
        row.bank_net_minor = fact.bank_net_minor
        # No eligibility re-interpretation after submission: a verified paid-bank
        # fact is booked, while later case disputes remain independently held.
        settlement(db, order, row, fact, now)
    row.state = fact.outcome
    row.external_operation_id = fact.external_operation_id
    row.last_observed_at = fact.observed_at
    db.flush()
    if fact.outcome == "succeeded":
        enqueue(db, order.id, uuid5(NAMESPACE, "settled:" + str(row.id)))
    return dto(row)


class ConfirmWithdrawal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    quote_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    acknowledged: bool = Field(strict=True)


def confirm_withdrawal(db, buyer_id, order_id, reference, command, *, now=None):
    """Buyer consents to the exact server quote. No provider IO or money moves."""
    now = now or utcnow()
    order = refund_bank.owned(db, buyer_id, order_id, lock=True)
    row = db.scalar(select(RefundOperation).where(RefundOperation.order_id == order.id,
        RefundOperation.reference == reference).with_for_update())
    if not row: reject("Refund quote unavailable", 404)
    if now < row.created_at:
        reject("Refund confirmation cannot precede its quote", 409)
    if not command.acknowledged or command.quote_version != row.fingerprint:
        reject("Review and confirm the current refund quote", 409)
    if row.buyer_fee_confirmation_id:
        if row.buyer_fee_confirmation_id != command.client_id:
            reject("This refund quote already has a confirmation", 409)
        return dto(row)
    if row.state != "awaiting_confirmation": reject("Refund quote changed; refresh it", 409)
    other = db.scalar(select(RefundOperation.id).where(RefundOperation.buyer_fee_confirmation_id == command.client_id,
        RefundOperation.id != row.id).limit(1))
    if other: reject("Confirmation belongs to another refund", 409)
    latest = refund_bank.latest(db, order.id, buyer_id)
    current = refund_plans.scope(db, order, row.source_kind, row.source_id, now=now)
    if (now >= row.expires_at or not latest or latest.id != row.bank_id or latest.state != "confirmed"
        or latest.expires_at <= now or not current["eligible"] or current["version"] != row.plan["version"]):
        row.state = "cancelled"
        enqueue(db, order.id, command.client_id)
        db.flush()
        return dto(row)
    row.buyer_fee_confirmation_id, row.buyer_fee_confirmed_at = command.client_id, now
    row.state = "prepared"
    db.flush()
    jobs.enqueue(db, "commerce.refund.execute", {"refund_id": row.id})
    return dto(row)


def expire_unconfirmed(db, order_id, *, now=None):
    now = now or utcnow()
    rows = list(db.scalars(select(RefundOperation).where(RefundOperation.order_id == order_id,
        RefundOperation.state == "awaiting_confirmation", RefundOperation.expires_at <= now).with_for_update()))
    for row in rows: row.state = "cancelled"
    db.flush()
    return len(rows)

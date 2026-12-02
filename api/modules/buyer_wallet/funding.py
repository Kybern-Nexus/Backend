"""Exact merchant consent and original-party cash debt; no browser transfer authority."""

import json
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_crypto import open_payload, seal
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.modules.catalog.service import owned_store
from api.modules.commerce import (
    ledger,
    payouts,
    refund_fees,
    refund_plans,
    shipments,
    store_credit,
)
from api.modules.commerce.ledger_models import LedgerEntry, LedgerItem, LedgerJournal
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.service import reject
from api.modules.commerce.store_credit_models import StoreCredit

from .contracts import digest as receipt_digest
from .funding_models import FundingObservation, RefundFunding
from .models import WalletCredit, WalletRefund
from . import released

RUN = "buyer_wallet.funding"
TERMINAL = {"credited", "failed", "expired", "review"}


def cash(db, refund_id):
    return int(
        db.scalar(
            select(func.coalesce(func.sum(RefundFunding.amount_minor), 0)).where(
                RefundFunding.refund_id == refund_id, RefundFunding.state == "credited"
            )
        )
        or 0
    )


def active(db, refund_id):
    return db.scalar(
        select(RefundFunding).where(
            RefundFunding.refund_id == refund_id,
            RefundFunding.state.not_in({"failed", "expired"}),
        )
    )


def aad(row, phase):
    return f"payluk:refund-funding:v1:{row.id}:{row.credential_scope}:{phase}"


def secret(row, config):
    return json.loads(
        open_payload(row.context, aad(row, "recipient"), config), parse_float=Decimal
    )


def retain(db, row, phase, data, config):
    obs = FundingObservation(
        id=uuid4(),
        funding_id=row.id,
        phase=phase,
        digest=receipt_digest(data),
        ciphertext="",
    )
    obs.ciphertext = seal(
        canonical(data).encode(), aad(row, f"observation:{obs.id}:{obs.digest}"), config
    )
    db.add(obs)


def version(row):
    values = [
        row.reference,
        row.source_version,
        row.amount_minor,
        row.fee_minor,
        row.context,
        row.sender_operation_id,
        row.credential_scope,
        row.expires_at.isoformat(),
    ]
    if row.funding_kind == "post_release":
        values.extend([row.funding_kind, row.release_fingerprint])
    return ledger.digest(values)


def dto(row):
    return {
        "reference": row.reference,
        "state": row.state,
        "amount_minor": row.amount_minor,
        "fee_minor": row.fee_minor,
        "total_debit_minor": row.amount_minor + row.fee_minor
        if row.fee_minor is not None
        else None,
        "quote_version": row.quote_version,
        "expires_at": row.expires_at,
        "confirmation_required": row.state == "quoted" and row.expires_at > utcnow(),
        "message": "The provider transfer changed after credit. The affected cash is held for reconciliation; do not send another refund."
        if row.reconciliation_required_at
        else "Refund balance reached the buyer wallet."
        if row.state == "credited"
        else "This transfer needs review; do not submit another payment."
        if row.state == "review"
        else None,
    }


def validate(db, refund, config, funding=None):
    credit = db.scalar(select(WalletCredit).where(WalletCredit.refund_id == refund.id))
    order = db.get(CheckoutOrder, refund.order_id)
    binding = db.get(PaylukOrderBinding, refund.attempt_id)
    buyer = db.get(PaylukCustomerBinding, binding.buyer_binding_id) if binding else None
    seller = (
        db.get(PaylukCustomerBinding, binding.seller_binding_id) if binding else None
    )
    post_release = released.is_released(refund)
    if (
        not binding
        or binding.credential_scope != credential_scope(config)
        or refund.credential_scope != binding.credential_scope
        or not buyer
        or not seller
        or buyer.user_id != refund.buyer_id
        or buyer.state != "verified"
        or seller.state != "verified"
        or refund.state != "partial"
        or not (post_release or refund.reason == "original_escrow_fee_pending")
        or not post_release
        and (
            not credit
            or not credit.journal_id
            or credit.amount_minor != refund.credited_minor
            or not store_credit.protected_refund(db, refund)
        )
        or post_release
        and credit is not None
        or db.scalar(select(StoreCredit.id).where(StoreCredit.refund_id == refund.id))
        or cash(db, refund.id)
    ):
        reject("This refund balance requires reconciliation", 409)
    if post_release:
        try:
            fingerprint = released.proof(db, refund, config)
        except ValueError:
            reject("Original release evidence requires reconciliation", 409)
        if funding and (
            funding.funding_kind != "post_release"
            or funding.release_fingerprint != fingerprint
        ):
            reject("Original release evidence changed", 409)
    plan = refund_plans.scope(db, order, refund.source_kind, refund.source_id)
    fields = ("item_id", "refund_quantity", "reason", "amount_minor")
    if (
        not (plan["eligible"] or post_release and plan.get("seller_funding_eligible"))
        or post_release
        and plan != refund.plan
        or plan.get("deductions_minor")
        and not refund_fees.acknowledged(db, order, plan)
        or plan["amount_minor"] != refund.expected_minor
        or sorted(tuple(i.get(k) for k in fields) for i in plan["items"])
        != sorted(tuple(i.get(k) for k in fields) for i in refund.plan["items"])
    ):
        reject("The approved refund changed. Refresh before paying", 409)
    pending = refund.expected_minor - refund.credited_minor
    if (
        pending <= 0
        or not post_release
        and pending
        > sum(line.get("provider_fee_reversal_cap", 0) for line in refund.plan["items"])
    ):
        reject("There is no outstanding cash refund", 409)
    return order, binding, buyer, seller, pending


def request(db, user, reference, client_id, expected_minor, config):
    store = owned_store(db, user)
    payouts.gate(db, store.id)
    refund = db.scalar(
        select(WalletRefund)
        .join(CheckoutOrder, CheckoutOrder.id == WalletRefund.order_id)
        .where(WalletRefund.reference == reference, CheckoutOrder.store_id == store.id)
    )
    if not refund:
        reject("Refund unavailable", 404)
    db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == refund.order_id)
        .with_for_update()
    )
    store_credit.lock(db, refund.buyer_id)
    old = db.scalar(
        select(RefundFunding).where(
            RefundFunding.seller_id == user.id, RefundFunding.client_id == client_id
        )
    )
    if old:
        if old.refund_id != refund.id or old.amount_minor != expected_minor:
            reject("This funding request changed", 409)
        return old
    current = active(db, refund.id)
    if current:
        if current.seller_id != user.id or current.amount_minor != expected_minor:
            reject("Review the original seller and refund amount", 409)
        if (
            current.state not in TERMINAL
            and not current.confirmed_at
            and current.expires_at <= utcnow()
            and (not current.lease_until or current.lease_until <= utcnow())
        ):
            current.state = "expired"
            db.flush()
        else:
            return current
    order, binding, buyer, seller, pending = validate(db, refund, config)
    if seller.user_id != user.id or expected_minor != pending:
        reject("Review the original seller and refund amount", 409)
    row = RefundFunding(
        id=uuid4(),
        reference="MF" + uuid4().hex[:28],
        refund_id=refund.id,
        seller_id=user.id,
        buyer_id=refund.buyer_id,
        store_id=store.id,
        client_id=client_id,
        credential_scope=binding.credential_scope,
        source_version=refund.source_version,
        funding_kind="post_release" if released.is_released(refund) else "original_fee",
        release_fingerprint=released.proof(db, refund, config)
        if released.is_released(refund)
        else None,
        seller_customer_id=seller.customer_id,
        buyer_customer_id=buyer.customer_id,
        amount_minor=pending,
        expires_at=utcnow() + timedelta(minutes=10),
        allocations=[],
    )
    db.add(row)
    db.flush()
    jobs.enqueue(db, RUN, {"funding_id": row.id})
    return row


def owned(db, user, reference):
    store = owned_store(db, user)
    payouts.gate(db, store.id)
    row = db.scalar(
        select(RefundFunding).where(
            RefundFunding.reference == reference,
            RefundFunding.seller_id == user.id,
            RefundFunding.store_id == store.id,
        )
    )
    if not row:
        reject("Refund funding unavailable", 404)
    return row


def selections(db, row, gross, config):
    # Bounded complete lock set, in the same store/order/item order as payouts.
    balances = (
        select(
            LedgerItem.id,
            LedgerItem.order_id,
            (-func.sum(LedgerEntry.amount_minor)).label("cash"),
        )
        .join(LedgerEntry, LedgerEntry.item_id == LedgerItem.id)
        .join(CheckoutOrder, CheckoutOrder.id == LedgerItem.order_id)
        .join(PaymentAttempt, PaymentAttempt.id == LedgerItem.attempt_id)
        .join(PaylukOrderBinding, PaylukOrderBinding.attempt_id == PaymentAttempt.id)
        .join(
            PaylukCustomerBinding,
            PaylukCustomerBinding.id == PaylukOrderBinding.seller_binding_id,
        )
        .where(
            CheckoutOrder.store_id == row.store_id,
            PaymentAttempt.provider == "payluk",
            PaylukCustomerBinding.user_id == row.seller_id,
            LedgerEntry.account == "seller_available",
        )
        .group_by(LedgerItem.id, LedgerItem.order_id)
        .having(func.sum(LedgerEntry.amount_minor) < 0)
        .order_by(LedgerItem.order_id, LedgerItem.id)
        .limit(config.PAYOUT_MAX_ALLOCATION_ITEMS)
    )
    refund = db.get(WalletRefund, row.refund_id)
    original = (
        released.original_sources(db, refund)
        if row.funding_kind == "post_release"
        else []
    )
    candidates = []
    covered = sum(c[2] for c in original)
    for candidate in db.execute(balances):
        if covered >= gross:
            break
        candidates.append(candidate)
        covered += int(candidate.cash)
        if covered >= gross:
            break
    order_ids = sorted({c.order_id for c in candidates} | {refund.order_id}, key=str)
    orders = {
        i: db.scalar(
            select(CheckoutOrder)
            .where(CheckoutOrder.id == i)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        for i in order_ids
    }
    left = gross
    result = []
    if original:
        # Recompute after acquiring the complete original/source order lock set.
        for item, account, cap in released.original_sources(db, refund):
            take = min(left, cap)
            if take:
                result.append(
                    {"item_id": str(item.id), "account": account, "amount_minor": take}
                )
                left -= take
    for c in candidates:
        item = db.scalar(
            select(LedgerItem).where(LedgerItem.id == c.id).with_for_update()
        )
        amount = min(
            left, max(0, ledger.item_balances(db, item.id)["seller_available"])
        )
        if amount and (
            item.order_id == refund.order_id
            and row.funding_kind == "post_release"
            or shipments.paid_scope(db, orders[item.order_id])
        ):
            result.append(
                {
                    "item_id": str(item.id),
                    "amount_minor": amount,
                    **(
                        {"account": "seller_available"}
                        if row.funding_kind == "post_release"
                        else {}
                    ),
                }
            )
            left -= amount
        if not left:
            break
    if left:
        reject(
            "Insufficient eligible available proceeds for this refund and its transfer fee",
            409,
        )
    return result


def movement(db, row, phase, source, target, now):
    for line in row.allocations:
        item = db.get(LedgerItem, UUID(line["item_id"]))
        ledger.post(
            db,
            db.get(PaymentAttempt, item.attempt_id),
            db.get(CheckoutOrder, item.order_id),
            kind="proceeds_transfer",
            key=ledger.source_key(
                "payluk", f"refund_funding_{phase}", allocation_key(row, line)
            ),
            entries=[
                (
                    item.id,
                    line.get("account", source) if phase == "reserve" else source,
                    line["amount_minor"],
                ),
                (
                    item.id if target != "provider_clearing" else None,
                    line.get("account", target) if phase == "failure" else target,
                    -line["amount_minor"],
                ),
            ],
            effective_at=now,
            now=now,
            provenance={
                "refund_funding_id": str(row.id),
                "authority_kind": "refund_funding_" + phase,
            },
        )


def confirm(db, user, reference, quote_version, acknowledged, config):
    row = owned(db, user, reference)
    if row.confirmed_at:
        if row.quote_version != quote_version or acknowledged is not True:
            reject("Funding confirmation changed", 409)
        return row
    if (
        row.state != "quoted"
        or row.expires_at <= utcnow()
        or row.quote_version != quote_version
        or version(row) != quote_version
        or acknowledged is not True
    ):
        reject("Review and confirm the current refund transfer quote", 409)
    try:
        allocations = selections(db, row, row.amount_minor + row.fee_minor, config)
    except ValueError:
        reject("Refund funding conditions changed. Review the case before paying", 409)
    store_credit.lock(db, row.buyer_id)
    validate(db, db.get(WalletRefund, row.refund_id), config, row)
    row.allocations = allocations
    row.confirmed_at = utcnow()
    row.state = "confirmed"
    row.phase = "recheck"
    movement(
        db, row, "reserve", "seller_available", "seller_processing", row.confirmed_at
    )
    db.flush()
    jobs.enqueue(db, RUN, {"funding_id": row.id})
    return row


def complete(db, row, observed, config):
    """Post the real seller debit, compensation and buyer cash atomically."""
    from api.modules.commerce import refund_supplements
    from api.modules.commerce.after_sales_settlement import record
    from api.modules.commerce.allocation import allocate_delivery

    from . import transfers

    refund = db.get(WalletRefund, row.refund_id)
    order, binding, buyer, seller, pending = validate(db, refund, config, row)
    if (
        row.amount_minor != pending
        or row.source_version != refund.source_version
        or buyer.customer_id != row.buyer_customer_id
        or seller.customer_id != row.seller_customer_id
    ):
        reject("Refund funding identity changed", 409)
    weights = {
        line["item_id"]: line["amount_minor"]
        if row.funding_kind == "post_release"
        else line.get("provider_fee_reversal_cap", 0)
        for line in refund.plan["items"]
    }
    if sum(weights.values()) < pending:
        reject("Refund shortfall needs an approved funding allocation", 409)
    shares = allocate_delivery(pending, weights)

    class VerifiedTransfer:
        def verify(self, db, fact):
            # Decrypt and recheck both immutable customer-scoped receipt copies.
            from api.infrastructure.payluk import provider_environment

            for phase, direction, customer, fee, operation in [
                (
                    "sender",
                    "debit",
                    row.seller_customer_id,
                    row.fee_minor,
                    row.sender_operation_id,
                ),
                ("buyer", "credit", row.buyer_customer_id, 0, row.buyer_operation_id),
            ]:
                raw = json.loads(
                    open_payload(
                        getattr(row, phase + "_record"), aad(row, phase), config
                    ),
                    parse_float=Decimal,
                )
                _, _, state, _ = transfers.receipt(
                    raw,
                    reference=row.reference,
                    customer_id=customer,
                    amount_minor=row.amount_minor,
                    direction=direction,
                    wallet=secret(row, config),
                    earliest=row.submitted_at,
                    now=utcnow(),
                    merchant_id=config.PAYLUK_MERCHANT_ID,
                    environment=provider_environment(config),
                    fee_minor=fee,
                    operation_id=operation,
                )
                if state != "success":
                    return False
            return (
                fact.provider == "payluk"
                and fact.order_id == order.id
                and fact.source_kind == refund.source_kind
                and fact.source_id == refund.source_id
                and fact.amount_minor == shares.get(str(fact.item_id))
                and fact.event_id == row.reference + ":" + str(fact.item_id)
                and fact.observed_at == observed
            )

    movement(db, row, "paid", "seller_processing", "provider_clearing", observed)
    for line in refund.plan["items"]:
        amount = shares[line["item_id"]]
        if amount:
            refund_supplements.record(
                db,
                refund_supplements.VerifiedFunding(
                    provider="payluk",
                    event_id=row.reference + ":" + line["item_id"],
                    order_id=order.id,
                    item_id=UUID(line["item_id"]),
                    source_kind=refund.source_kind,
                    source_id=refund.source_id,
                    amount_minor=amount,
                    observed_at=observed,
                ),
                authority=VerifiedTransfer(),
                now=utcnow(),
            )
    entries = [
        (UUID(k), "seller_held", amount) for k, amount in shares.items() if amount
    ]
    entries.append((None, "provider_clearing", -pending))
    journal = ledger.post(
        db,
        db.get(PaymentAttempt, refund.attempt_id),
        order,
        kind="refund",
        key=ledger.source_key("payluk", "refund_funding_credit", row.reference),
        entries=entries,
        effective_at=observed,
        now=utcnow(),
        provenance={
            "refund_funding_id": str(row.id),
            "wallet_refund_id": str(refund.id),
            "buyer_cash_minor": pending,
        },
    )
    row.journal_id = journal.id
    row.credited_at = observed
    row.state = "credited"
    row.phase = "sender"
    row.next_at = utcnow() + timedelta(
        seconds=config.PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS
    )
    db.flush()
    credit = db.scalar(select(WalletCredit).where(WalletCredit.refund_id == refund.id))
    for line in refund.plan["items"]:
        record(
            db,
            order,
            refund.source_kind,
            refund.source_id,
            line,
            journal=journal
            if row.funding_kind == "post_release"
            else db.get(LedgerJournal, credit.journal_id),
            refund_funding=row,
            funding_minor=shares[line["item_id"]],
            seller_funding_minor=shares[line["item_id"]]
            - sum(
                a["amount_minor"]
                for a in row.allocations
                if a["item_id"] == line["item_id"]
                and a.get("account") == "commission_pending"
            ),
            now=utcnow(),
        )
    refund.state = "credited"
    refund.reason = None


def blocks_credit(db, refund_id):
    row = active(db, refund_id)
    return bool(
        row
        and (
            row.confirmed_at is not None
            or row.expires_at > utcnow()
            or row.lease_until
            and row.lease_until > utcnow()
        )
    )


def allocation_key(row, line):
    return (
        row.reference
        + ":"
        + line["item_id"]
        + (":" + line["account"] if "account" in line else "")
    )


def reservation_proof(db, row):
    if (
        not row.allocations
        or len({allocation_key(row, line) for line in row.allocations})
        != len(row.allocations)
        or any(
            type(line["amount_minor"]) is not int or line["amount_minor"] <= 0
            for line in row.allocations
        )
        or sum(line["amount_minor"] for line in row.allocations)
        != row.amount_minor + row.fee_minor
    ):
        raise ValueError("Refund funding reservation changed")
    required = {}
    for line in row.allocations:
        required[line["item_id"]] = (
            required.get(line["item_id"], 0) + line["amount_minor"]
        )
    for line in row.allocations:
        item_id = UUID(line["item_id"])
        journal = db.scalar(
            select(LedgerJournal).where(
                LedgerJournal.source_key
                == ledger.source_key(
                    "payluk",
                    "refund_funding_reserve",
                    allocation_key(row, line),
                )
            )
        )
        if (
            not journal
            or not journal.sealed
            or journal.amount_minor != line["amount_minor"]
            or journal.provenance.get("refund_funding_id") != str(row.id)
            or ledger.item_balances(db, item_id)["seller_processing"]
            < required[line["item_id"]]
        ):
            raise ValueError("Verified refund funding reservation required")

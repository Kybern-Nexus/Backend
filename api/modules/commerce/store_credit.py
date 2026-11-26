"""Buyer-elected same-seller debt redemption; never a cash wallet or provider write."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy import text as sql

from api.infrastructure.jobs.models import utcnow
from api.v1.app.store.models.store_model import Store
from api.v1.utils.config import settings

from .allocation import allocate_delivery, money
from .order_models import CheckoutOrder
from .payment_models import PaymentAttempt, PaymentRecovery
from .service import reject
from .store_credit_models import StoreCredit, StoreCreditEvent, StoreCreditUse

POLICY = "same-seller-refund-debt-v1"


def lock(db, buyer_id):
    db.execute(
        sql("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "store-credit:" + str(buyer_id)},
    )


def audit(db, use, kind):
    seq = (
        int(
            db.scalar(
                select(func.coalesce(func.max(StoreCreditEvent.sequence), 0)).where(
                    StoreCreditEvent.order_id == use.order_id
                )
            )
            or 0
        )
        + 1
    )
    db.add(
        StoreCreditEvent(
            order_id=use.order_id, kind=kind, sequence=seq, created_at=utcnow()
        )
    )


def release_safe(db, use):
    order = db.get(CheckoutOrder, use.order_id)
    if use.state != "reserved" or order.status == "paid":
        return
    active = db.scalar(
        select(PaymentAttempt.id)
        .where(
            PaymentAttempt.order_id == order.id,
            PaymentAttempt.state.in_(
                {"created", "pending", "unknown", "review", "refund_required"}
            ),
        )
        .limit(1)
    )
    recovery = db.scalar(
        select(PaymentRecovery.attempt_id)
        .join(PaymentAttempt)
        .where(PaymentAttempt.order_id == order.id, PaymentRecovery.state == "open")
        .limit(1)
    )
    confirmed = db.scalar(
        select(PaymentAttempt.id)
        .where(PaymentAttempt.order_id == order.id, PaymentAttempt.state == "confirmed")
        .limit(1)
    )
    if (
        not active
        and not recovery
        and not confirmed
        and (order.status in {"unpaid", "cancelled", "expired", "refunded"})
    ):
        use.state = "released"
        audit(db, use, "released")
        db.flush()


def positions(db, buyer_id, store_id, *, excluding=None):
    lock(db, buyer_id)
    grants = list(
        db.scalars(
            select(StoreCredit)
            .where(StoreCredit.buyer_id == buyer_id, StoreCredit.store_id == store_id)
            .order_by(StoreCredit.created_at, StoreCredit.id)
        )
    )
    store = db.get(Store, store_id)
    from api.v1.app.enums.enums import StoreStatus

    values = {
        str(g.id): g.amount_minor
        for g in grants
        if store
        and not store.deleted_at
        and store.store_status == StoreStatus.ACTIVE
        and g.seller_id == store.owner_id
        and g.policy == POLICY
    }
    for use in db.scalars(
        select(StoreCreditUse)
        .where(StoreCreditUse.buyer_id == buyer_id, StoreCreditUse.store_id == store_id)
        .execution_options(populate_existing=True)
    ):
        order = db.get(CheckoutOrder, use.order_id)
        if use.state == "reserved" and order.expires_at <= utcnow():
            release_safe(db, use)
        if use.order_id == excluding and use.state == "reserved":
            continue
        if use.state in {"reserved", "consumed"}:
            for ident, amount in use.allocations.items():
                if ident in values:
                    values[ident] -= amount
    if any(v < 0 for v in values.values()):
        reject("Store credit requires reconciliation", 503)
    return grants, values


def balance(db, buyer_id, store_id):
    grants, values = positions(db, buyer_id, store_id)
    store = db.get(Store, store_id)
    consumed = sum(
        use.amount_minor
        for use in db.scalars(
            select(StoreCreditUse).where(
                StoreCreditUse.buyer_id == buyer_id,
                StoreCreditUse.store_id == store_id,
                StoreCreditUse.state == "consumed",
            )
        )
    )
    owed = sum(g.amount_minor for g in grants) - consumed
    return {
        "owed_minor": owed,
        "unavailable_or_reserved_minor": owed - sum(values.values()),
        "store_name": store.store_name if store else "Store unavailable",
        "available_minor": sum(values.values()),
        "currency": "NGN",
        "cash_wallet": False,
        "minimum_cash_payment_minor": settings.PAYLUK_STANDARD_MINIMUM_MINOR,
        "policy": POLICY,
    }


def apply_review(db, buyer_id, body, snapshot, *, order_id=None):
    amount = body.store_credit_minor
    if not amount:
        return
    money(amount)
    _, values = positions(db, buyer_id, body.store_id, excluding=order_id)
    if amount > sum(values.values()):
        reject("Store credit changed. Review the available balance", 409)
    subtotal = snapshot["merchandise_subtotal_minor"]
    # Apply only against goods. Leave a supported cash merchandise amount;
    # delivery/taxes cannot be used to circumvent the standard escrow minimum.
    if amount > subtotal or subtotal - amount < settings.PAYLUK_STANDARD_MINIMUM_MINOR:
        reject(
            "Credit would leave less than the supported minimum cash payment. Increase the basket or use less credit",
            409,
        )
    shares = allocate_delivery(
        amount, {i["key"]: i["total_minor"] for i in snapshot["items"]}
    )
    for line in snapshot["items"]:
        line["goods_total_minor"] = line["total_minor"]
        line["agreed_total_minor"] = line.get("agreed_total_minor", line["total_minor"])
        line["store_credit_minor"] = shares[line["key"]]
        line["total_minor"] -= shares[line["key"]]
    snapshot["store_credit"] = {
        "policy": POLICY,
        "amount_minor": amount,
        "minimum_cash_payment_minor": settings.PAYLUK_STANDARD_MINIMUM_MINOR,
    }
    snapshot["goods_subtotal_minor"] = subtotal
    snapshot["merchandise_subtotal_minor"] -= amount
    if snapshot["known_total_minor"] is not None:
        snapshot["known_total_minor"] -= amount


def reserve(db, order):
    terms = order.snapshot.get("store_credit")
    if not terms:
        return
    lock(db, order.buyer_id)
    if order.status != "unpaid" or order.expires_at <= utcnow():
        reject("Order is no longer available for credit reservation", 409)
    use = db.get(StoreCreditUse, order.id, populate_existing=True)
    if use and use.state in {"reserved", "consumed"}:
        return
    grants, values = positions(db, order.buyer_id, order.store_id)
    left = terms["amount_minor"]
    allocations = {}
    for grant in grants:
        take = min(left, values.get(str(grant.id), 0))
        if take:
            allocations[str(grant.id)] = take
            left -= take
        if not left:
            break
    if left:
        reject("Store credit is no longer available. Prepare a new checkout", 409)
    if not use:
        use = StoreCreditUse(
            order_id=order.id,
            buyer_id=order.buyer_id,
            store_id=order.store_id,
            amount_minor=terms["amount_minor"],
            allocations=allocations,
            state="reserved",
            created_at=utcnow(),
        )
        db.add(use)
        db.flush()
    else:
        use.allocations = allocations
        use.state = "reserved"
    audit(db, use, "reserved")
    db.flush()


def validate_reserved(db, order):
    if not order.snapshot.get("store_credit"):
        return
    lock(db, order.buyer_id)
    use = db.get(StoreCreditUse, order.id, populate_existing=True)
    store = db.get(Store, order.store_id)
    if (
        not use
        or use.state not in {"reserved", "consumed"}
        or use.amount_minor != order.snapshot["store_credit"]["amount_minor"]
        or any(
            db.get(StoreCredit, UUID(k)).seller_id != store.owner_id
            for k in use.allocations
        )
    ):
        reject("The reserved store credit requires review", 409)


def payment_result(db, attempt):
    order = db.get(CheckoutOrder, attempt.order_id)
    if not order.snapshot.get("store_credit"):
        return
    lock(db, order.buyer_id)
    use = db.get(StoreCreditUse, order.id, populate_existing=True)
    if not use:
        reject("Reserved store credit unavailable", 409)
    if attempt.state == "confirmed":
        if use.state == "consumed":
            return
        validate_reserved(db, order)
        if use.state == "reserved":
            use.state = "consumed"
            use.consumed_at = utcnow()
            audit(db, use, "consumed")
            db.flush()
    else:
        release_safe(db, use)


def restore(db, order, settlement, line):
    amount = line.get("store_credit_restore_minor", 0)
    if not amount:
        return
    lock(db, order.buyer_id)
    if db.scalar(
        select(StoreCredit.id).where(StoreCredit.settlement_id == settlement.id)
    ):
        return
    use = db.get(StoreCreditUse, order.id, populate_existing=True)
    if not use or use.state != "consumed":
        reject("Credit restoration requires the original paid redemption", 409)
    from .after_sales_models import AfterSaleSettlement
    from .ledger_models import LedgerItem
    from .refund_plans import share

    item = db.get(LedgerItem, settlement.item_id)
    prior = sum(
        (
            r.quantity
            for r in db.scalars(
                select(AfterSaleSettlement).where(
                    AfterSaleSettlement.item_id == item.id,
                    AfterSaleSettlement.outcome == "refunded",
                    AfterSaleSettlement.id != settlement.id,
                )
            )
        ),
        start=Decimal(0),
    )
    basis = item.terms["selection"].get("store_credit_minor", 0)
    expected = share(basis, prior + settlement.quantity, item.quantity) - share(
        basis, prior, item.quantity
    )
    if settlement.outcome != "refunded" or amount != expected:
        reject("Credit restoration does not match the original paid quantity", 409)
    # A store's ownership cannot change the debtor; use the original debt owner.
    owners = {db.get(StoreCredit, UUID(k)).seller_id for k in use.allocations}
    if len(owners) != 1:
        reject("Credit ownership needs reconciliation", 409)
    from .after_sales_models import AfterSaleSettlement

    restored = int(
        db.scalar(
            select(func.coalesce(func.sum(StoreCredit.amount_minor), 0))
            .join(
                AfterSaleSettlement, StoreCredit.settlement_id == AfterSaleSettlement.id
            )
            .where(AfterSaleSettlement.order_id == order.id)
        )
        or 0
    )
    if restored + amount > use.amount_minor:
        reject("Credit restoration exceeds the paid credit", 409)
    db.add(
        StoreCredit(
            buyer_id=order.buyer_id,
            store_id=order.store_id,
            seller_id=owners.pop(),
            settlement_id=settlement.id,
            amount_minor=amount,
            policy=POLICY,
            created_at=utcnow(),
        )
    )
    db.flush()


def accept_shortfall(db, buyer_id, reference, *, acknowledged, expected_minor):
    from api.infrastructure.payluk_models import PaylukCustomerBinding
    from api.infrastructure.payluk_order_models import PaylukOrderBinding
    from api.modules.buyer_wallet.models import WalletCredit, WalletRefund

    from .after_sales_settlement import record
    from .ledger_models import LedgerItem

    if acknowledged is not True:
        reject("Confirm the same-store credit terms", 422)
    refund = db.scalar(
        select(WalletRefund).where(
            WalletRefund.reference == reference, WalletRefund.buyer_id == buyer_id
        )
    )
    if not refund:
        reject("Refund unavailable", 404)
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == refund.order_id)
        .with_for_update()
    )
    lock(db, buyer_id)
    db.refresh(refund)
    old = db.scalar(select(StoreCredit).where(StoreCredit.refund_id == refund.id))
    if old:
        if old.amount_minor != expected_minor:
            reject("The accepted credit amount changed", 409)
        return old
    from api.modules.buyer_wallet.funding import blocks_credit

    if blocks_credit(db, refund.id):
        reject("A cash refund transfer is already being reviewed or processed", 409)
    order = db.get(CheckoutOrder, refund.order_id)
    credit = db.scalar(select(WalletCredit).where(WalletCredit.refund_id == refund.id))
    pending = refund.expected_minor - refund.credited_minor
    caps = sum(
        i.get("provider_fee_reversal_cap", 0) for i in refund.plan.get("items", [])
    )
    if (
        refund.state != "partial"
        or refund.reason != "original_escrow_fee_pending"
        or not credit
        or not credit.journal_id
        or credit.amount_minor != refund.credited_minor
        or not 0 < pending < settings.PAYLUK_TRANSFER_MINIMUM_MINOR
        or pending != expected_minor
        or pending > caps
        or not protected_refund(db, refund)
        or not refund.plan.get("items")
    ):
        reject("This refund is not eligible for same-store shortfall credit", 409)
    from . import refund_plans

    current = refund_plans.scope(db, order, refund.source_kind, refund.source_id)
    fields = ("item_id", "refund_quantity", "reason", "amount_minor")
    frozen = sorted(tuple(i.get(k) for k in fields) for i in refund.plan["items"])
    live = sorted(tuple(i.get(k) for k in fields) for i in current["items"])
    if (
        not current["eligible"]
        or current["amount_minor"] != refund.expected_minor
        or frozen != live
    ):
        reject("The approved refund changed. Refresh before accepting credit", 409)
    binding = db.get(PaylukOrderBinding, refund.attempt_id)
    seller = (
        db.get(PaylukCustomerBinding, binding.seller_binding_id) if binding else None
    )
    store = db.get(Store, order.store_id)
    from api.v1.app.enums.enums import StoreStatus

    if (
        not seller
        or not store
        or store.deleted_at
        or store.store_status != StoreStatus.ACTIVE
        or seller.user_id != store.owner_id
    ):
        reject("Original seller identity requires review", 409)
    grant = StoreCredit(
        buyer_id=buyer_id,
        store_id=order.store_id,
        seller_id=seller.user_id,
        refund_id=refund.id,
        amount_minor=pending,
        policy=POLICY,
        created_at=utcnow(),
    )
    db.add(grant)
    db.flush()
    for line in refund.plan["items"]:
        if not db.get(LedgerItem, UUID(line["item_id"])):
            reject("Original refund scope unavailable", 409)
        from .ledger_models import LedgerJournal

        record(
            db,
            order,
            refund.source_kind,
            refund.source_id,
            line,
            journal=db.get(LedgerJournal, credit.journal_id),
            store_credit_grant=grant,
            now=utcnow(),
        )
    return grant


def refund_status(db, refund):
    from api.modules.buyer_wallet.models import WalletCredit

    grant = db.scalar(select(StoreCredit).where(StoreCredit.refund_id == refund.id))
    from api.modules.buyer_wallet.funding import cash, blocks_credit

    amount = refund.expected_minor - refund.credited_minor - cash(db, refund.id)
    eligible = bool(
        not grant
        and not blocks_credit(db, refund.id)
        and refund.state == "partial"
        and refund.reason == "original_escrow_fee_pending"
        and 0 < amount < settings.PAYLUK_TRANSFER_MINIMUM_MINOR
        and refund.plan.get("items")
        and protected_refund(db, refund)
        and amount
        <= sum(i.get("provider_fee_reversal_cap", 0) for i in refund.plan["items"])
        and db.scalar(
            select(WalletCredit.id).where(
                WalletCredit.refund_id == refund.id,
                WalletCredit.journal_id.is_not(None),
            )
        )
    )
    return {
        "store_credit_issued_minor": grant.amount_minor if grant else 0,
        "store_credit_offer_minor": amount if eligible else 0,
        "store_credit_policy": POLICY,
        "pending_minor": max(0, amount - (grant.amount_minor if grant else 0)),
    }


def credit_only_refunds(db, order):
    if not order.snapshot.get("store_credit"):
        return
    from . import refund_plans
    from .after_sales_settlement import record

    for plan in refund_plans.all_sources(db, order):
        if (
            plan["eligible"]
            and plan["amount_minor"] == 0
            and any(i.get("store_credit_restore_minor", 0) for i in plan["items"])
        ):
            for line in plan["items"]:
                record(db, order, plan["source_kind"], UUID(plan["source_id"]), line)


def protected_refund(db, refund):
    lines = refund.plan.get("items", [])
    if not lines:
        return False
    if refund.source_kind == "dispute":
        return all(i.get("reason") == "seller_fault" for i in lines)
    if refund.source_kind == "cancellation":
        from .cancellation_models import RequestCancellation

        request = db.get(RequestCancellation, refund.source_id)
        return bool(
            request
            and request.order_id == refund.order_id
            and request.deadline_event_id
            and all(i.get("reason") == "undispatched_cancellation" for i in lines)
        )
    return False

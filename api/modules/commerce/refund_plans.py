"""Exact cumulative refund obligations from immutable paid and accepted terms."""

from decimal import Decimal
from fractions import Fraction
from uuid import UUID, uuid5

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.precision import decimal_quantity, text

from . import allocation, ledger, refund_fees
from .after_sales_models import AfterSaleSettlement, RefundOperation
from .ledger_models import LedgerItem
from .service import reject

NAMESPACE = UUID("5db6ca6b-2c93-4772-9878-c3d34290d727")
ACTIVE = {
    "awaiting_confirmation",
    "prepared",
    "submitting",
    "unknown",
    "pending",
    "needs_review",
    "succeeded",
}
# Product decision, not an adapter's guess. None preserves unknown charges.
CANCEL_DELIVERY_REFUND = True


def share(amount, qty, total):
    r = Fraction(amount) * Fraction(qty) / Fraction(total)
    return (2 * r.numerator + r.denominator) // (2 * r.denominator)


def price_basis(db, item):
    from .retention_models import RetentionAcceptance

    rows = list(
        db.scalars(
            select(RetentionAcceptance).where(
                RetentionAcceptance.terms["item_ids"].contains([str(item.id)])
            )
        )
    )
    if len(rows) > 1:
        reject("The paid price needs reconciliation")
    if rows:
        line = next(i for i in rows[0].terms["items"] if i["item_id"] == str(item.id))
        return line["new_paid_total_minor"], line["new_commission_minor"]
    return item.paid_merchandise_minor, item.commission_minor


def previous_quantities(db, item_id, *, excluding=None):
    qty = fault = Decimal(0)
    for op in db.scalars(
        select(RefundOperation).where(
            RefundOperation.order_id == db.get(LedgerItem, item_id).order_id,
            RefundOperation.bank_paid_at.is_not(None),
        )
    ):
        if excluding and (op.source_kind, str(op.source_id)) == excluding:
            continue
        for line in op.plan["items"]:
            if line["item_id"] == str(item_id):
                q = decimal_quantity(line["refund_quantity"])
                qty += q
                if line["reason"] in {"seller_fault", "undispatched_cancellation"}:
                    fault += q
    for settlement in db.scalars(
        select(AfterSaleSettlement).where(
            AfterSaleSettlement.item_id == item_id,
            AfterSaleSettlement.operation_id.is_(None),
            AfterSaleSettlement.outcome == "refunded",
        )
    ):
        if (
            excluding
            and (settlement.source_kind, str(settlement.source_id)) == excluding
        ):
            continue
        qty += settlement.quantity
        if settlement.data.get("line", {}).get("reason") in {
            "seller_fault",
            "undispatched_cancellation",
        }:
            fault += settlement.quantity
    return qty, fault


def scope(db, order, kind, ident, *, now=None):
    now = now or utcnow()
    selected = []
    ready = True
    blocks = []
    version_parts = []
    if kind == "dispute":
        from . import disputes, return_readiness, returns

        case = db.get(disputes.DisputeCase, ident)
        if not case or case.order_id != order.id:
            reject("Refund case unavailable", 404)
        view = disputes.view(db, case, now=now, messages=False)
        r = return_readiness.project(view)
        flow = returns.summary(db, case, {**view, "return_readiness": r}, now=now)
        ready = r["outcome_ready"]
        blocks.extend(r["blockers"])
        version_parts = [r["version"], flow["version"]]
        human = view["human_decision"]
        outcomes = (
            human["outcomes"]
            if human
            else {i["item_id"]: view["resolution"]["outcome"] for i in view["items"]}
            if view["resolution"]
            and view["resolution"]["state"] == "agreed_pending_execution"
            else {}
        )
        for line in view["items"]:
            outcome = outcomes.get(line["item_id"])
            if outcome == "keep_without_refund":
                continue
            if outcome not in {"refund_without_return", "return_for_refund"}:
                ready = False
                continue
            if (
                outcome == "return_for_refund"
                and not flow["return_condition_satisfied"]
            ):
                ready = False
                blocks.append("return_condition_pending")
            selected.append(
                (
                    UUID(line["item_id"]),
                    decimal_quantity(line["quantity"]),
                    "change_of_mind"
                    if case.reason == "change_of_mind"
                    else "seller_fault",
                    None,
                )
            )
    elif kind == "cancellation":
        from . import cancellations

        row = db.get(cancellations.RequestCancellation, ident)
        if not row or row.order_id != order.id:
            reject("Cancellation unavailable", 404)
        v = cancellations.view(db, row, now=now)
        ready = v["state"] == "refund_pending"
        version_parts = [v["state"], str(row.requested_at)]
        if not ready:
            blocks.append("cancellation_not_final")
        selected = [
            (
                UUID(i["item_id"]),
                decimal_quantity(i["quantity"]),
                "undispatched_cancellation",
                None,
            )
            for i in v["items"]
            if ready
        ]
    elif kind == "revised_price":
        from .retention_models import RetentionAcceptance

        row = db.get(RetentionAcceptance, ident)
        if not row:
            reject("Accepted revised price unavailable", 404)
        from .cancellation_models import RequestCancellation

        request = db.get(RequestCancellation, row.request_id)
        if request.order_id != order.id:
            reject("Accepted revised price unavailable", 404)
        version_parts = [str(row.id), row.terms]
        selected = [
            (UUID(i["item_id"]), Decimal(0), "price_reduction", i)
            for i in row.terms["items"]
            if i["refund_due_minor"] > 0
        ]
    else:
        reject("Unsupported refund source", 422)
    if kind == "cancellation" and selected:
        from api.modules.shipping.pickup import cancellation_pending
        from api.v1.utils.config import settings

        if cancellation_pending(db, order, settings):
            ready = False
            blocks.append("courier_cancellation_pending")
    plans = []
    for item_id, qty, reason, revision in selected:
        if db.scalar(
            select(AfterSaleSettlement.id).where(
                AfterSaleSettlement.source_kind == kind,
                AfterSaleSettlement.source_id == ident,
                AfterSaleSettlement.item_id == item_id,
            )
        ):
            continue
        item = db.get(LedgerItem, item_id)
        if not item or item.order_id != order.id:
            reject("Paid refund item unavailable", 404)
        prior, prior_fault = previous_quantities(
            db, item.id, excluding=(kind, str(ident))
        )
        if prior + qty > item.quantity:
            reject("Refund quantities exceed the remaining paid quantity")
        for pending in db.scalars(
            select(RefundOperation).where(
                RefundOperation.order_id == order.id,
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
            if (pending.source_kind, str(pending.source_id)) != (
                kind,
                str(ident),
            ) and any(i["item_id"] == str(item.id) for i in pending.plan["items"]):
                ready = False
                blocks.append("another_item_refund_pending")
        paid, commission = price_basis(db, item)
        if revision:
            merchandise = revision["refund_due_minor"]
            reversal = item.commission_minor - revision["new_commission_minor"]
            delivery = 0
            tax = 0
            fee_cap = seller_tax_cap = 0
        else:
            fault = (
                qty
                if reason in {"seller_fault", "undispatched_cancellation"}
                else Decimal(0)
            )
            before = allocation.cumulative_refund(
                paid_merchandise_minor=paid,
                original_commission_minor=commission,
                allocated_delivery_minor=item.fulfilment_minor
                if item.terms.get("fulfilment_method") == "delivery"
                else 0,
                purchased_quantity=text(item.quantity),
                refunded_quantity=text(prior),
                seller_fault_quantity=text(prior_fault),
            )
            after = allocation.cumulative_refund(
                paid_merchandise_minor=paid,
                original_commission_minor=commission,
                allocated_delivery_minor=item.fulfilment_minor
                if item.terms.get("fulfilment_method") == "delivery"
                else 0,
                purchased_quantity=text(item.quantity),
                refunded_quantity=text(prior + qty),
                seller_fault_quantity=text(prior_fault + fault),
            )
            merchandise = (
                after["merchandise_refund_minor"] - before["merchandise_refund_minor"]
            )
            reversal = (
                after["commission_reversal_minor"] - before["commission_reversal_minor"]
            )
            delivery = (
                after["original_delivery_refund_minor"]
                - before["original_delivery_refund_minor"]
            )
            tax = share(item.buyer_tax_minor, prior + qty, item.quantity) - share(
                item.buyer_tax_minor, prior, item.quantity
            )
        if not revision:
            fee_cap = share(
                item.provider_fee_minor, prior + qty, item.quantity
            ) - share(item.provider_fee_minor, prior, item.quantity)
            seller_tax_cap = share(
                item.seller_tax_minor, prior + qty, item.quantity
            ) - share(item.seller_tax_minor, prior, item.quantity)
        deductions = {
            "gross_minor": merchandise + delivery + tax,
            "retained_provider_fee_minor": 0,
            "retained_commission_minor": 0,
            "amount_minor": merchandise + delivery + tax,
        }
        if refund_fees.applies(order, reason) and not (
            kind == "cancellation" and row.deadline_event_id
        ):
            try:
                collected = refund_fees.collected(db, item.id)
                retained = share(collected, prior + qty, item.quantity) - share(
                    collected, prior, item.quantity
                )
                if retained > reversal:
                    raise ValueError("Collected commission needs reconciliation")
                deductions = refund_fees.deduction(
                    gross_minor=merchandise + delivery + tax,
                    provider_fee_minor=fee_cap,
                    collected_commission_minor=retained,
                )
                reversal -= retained
            except ValueError:
                ready = False
                blocks.append("refund_fee_reconciliation_required")
        elif (
            order.snapshot.get("return_policy", {}).get("refund_fees", {}).get("policy")
            == refund_fees.POLICY
        ):
            # Collected company revenue remains retained even for seller fault;
            # buyer protection is funded by the seller, never a smaller refund.
            try:
                collected = refund_fees.collected(db, item.id)
                retained = share(collected, prior + qty, item.quantity) - share(
                    collected, prior, item.quantity
                )
                if retained > reversal:
                    raise ValueError("Collected commission needs reconciliation")
                reversal -= retained
            except ValueError:
                ready = False
                blocks.append("refund_fee_reconciliation_required")
        selection = item.terms["selection"]
        credit_basis = selection.get("store_credit_minor", 0)
        credit_restore = (
            share(credit_basis, prior + qty, item.quantity)
            - share(credit_basis, prior, item.quantity)
            if not revision
            else 0
        )
        plans.append(
            {
                "item_id": str(item.id),
                "product_name": selection["product_name"],
                "variant_name": selection["variant_name"],
                "unit_name": selection["unit_name"],
                "refund_quantity": text(qty),
                "purchased_quantity": text(item.quantity),
                "reason": reason,
                "store_credit_restore_minor": credit_restore,
                "merchandise_minor": merchandise,
                "commission_reversal_minor": reversal,
                "delivery_minor": delivery,
                "buyer_tax_minor": tax,
                "provider_fee_reversal_cap": fee_cap,
                "seller_tax_reversal_cap": seller_tax_cap,
                "amount_minor": deductions["amount_minor"],
                "gross_minor": deductions["gross_minor"],
                "retained_provider_fee_minor": deductions[
                    "retained_provider_fee_minor"
                ],
                "retained_commission_minor": deductions["retained_commission_minor"],
                "basis_after": revision,
            }
        )
    amount = (
        sum(i["amount_minor"] for i in plans)
        if all(i["amount_minor"] is not None for i in plans)
        else None
    )
    settled = list(
        db.scalars(
            select(AfterSaleSettlement).where(
                AfterSaleSettlement.source_kind == kind,
                AfterSaleSettlement.source_id == ident,
            )
        )
    )
    if settled and not plans:
        ready = False
        blocks.append("already_settled")
    version = uuid5(
        NAMESPACE,
        ledger.digest(
            [
                kind,
                str(ident),
                version_parts,
                plans,
                [(str(s.id), s.outcome) for s in settled],
            ]
        ),
    )
    gross_total = sum(i["gross_minor"] for i in plans)
    deducted_total = sum(i["gross_minor"] - i["amount_minor"] for i in plans)
    effective_bps = (
        (deducted_total * 10000 + gross_total // 2) // gross_total if gross_total else 0
    )
    seller_financing = False
    if kind == "dispute" and plans and not ready:
        from .refund_financing import eligible as finance_eligible

        seller_financing = finance_eligible(db, order, case, view, blocks)
    return {
        **({"seller_funding_eligible": True} if seller_financing else {}),
        "effective_deduction_percent": f"{effective_bps // 100}.{effective_bps % 100:02d}",
        "source_kind": kind,
        "source_id": str(ident),
        "version": str(version),
        "eligible": bool(ready and plans),
        "blockers": sorted(set(blocks)),
        "items": plans,
        "amount_minor": amount,
        "gross_minor": sum(i["gross_minor"] for i in plans),
        "retained_provider_fee_minor": sum(
            i["retained_provider_fee_minor"] for i in plans
        ),
        "retained_commission_minor": sum(i["retained_commission_minor"] for i in plans),
        "deductions_minor": sum(i["gross_minor"] - i["amount_minor"] for i in plans),
        "fee_policy": order.snapshot.get("return_policy", {})
        .get("refund_fees", {})
        .get("policy"),
        "provider_fee_minor": None,
        "refund_completed": bool(
            settled and all(s.outcome in {"refunded", "repriced"} for s in settled)
        ),
    }


def all_sources(db, order, *, now=None):
    from .cancellation_models import RequestCancellation
    from .dispute_models import DisputeCase
    from .retention_models import RetentionAcceptance

    sources = [
        ("dispute", i)
        for i in db.scalars(
            select(DisputeCase.id).where(DisputeCase.order_id == order.id)
        )
    ]
    sources += [
        ("cancellation", i)
        for i in db.scalars(
            select(RequestCancellation.id).where(
                RequestCancellation.order_id == order.id
            )
        )
    ]
    sources += [
        ("revised_price", i)
        for i in db.scalars(
            select(RetentionAcceptance.id)
            .join(
                RequestCancellation,
                RequestCancellation.id == RetentionAcceptance.request_id,
            )
            .where(RequestCancellation.order_id == order.id)
        )
    ]
    return [scope(db, order, k, i, now=now) for k, i in sources]

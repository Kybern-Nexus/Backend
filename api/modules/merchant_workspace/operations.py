"""Whole-store operational counts and exact paid-merchandise reporting."""

from datetime import timedelta, datetime, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException
from sqlalchemy import select, func
from api.infrastructure.jobs.models import utcnow
from api.v1.app.store.managers.store_manager import public_store
from api.modules.catalog.service import owned_store
from api.modules.catalog.precision import text
from api.modules.catalog.observability import observed
from . import attention
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.shipment_models import OrderFulfilment, LifecycleEvent
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.after_sales_models import AfterSaleSettlement
from api.modules.commerce.dispute_models import DisputeCase, DisputeItem
from api.modules.conversations.models import (
    Conversation,
    NegotiationSession,
    SellerReview,
)


@observed("merchant.workspace.operations")
def summary(db, user, days=7, *, now=None):
    if days not in (1, 7, 30):
        raise HTTPException(422, "Choose a 1, 7 or 30 day reporting period")
    store = owned_store(db, user)
    now = now or utcnow()
    reporting_timezone = public_store(store, db)["hours_timezone"]
    try:
        zone = ZoneInfo(reporting_timezone)
    except (ZoneInfoNotFoundError, TypeError):
        raise HTTPException(
            409, "Update the store reporting timezone before using sales reports"
        ) from None
    today = now.astimezone(zone).date()
    first = today - timedelta(days=days - 1)
    start = datetime.combine(first, time.min, tzinfo=zone).astimezone(timezone.utc)
    scope = (
        CheckoutOrder.store_id == store.id,
        OrderFulfilment.paid_at >= start,
        OrderFulfilment.paid_at < now,
    )
    day = func.date(func.timezone(reporting_timezone, OrderFulfilment.paid_at))
    totals = db.execute(
        select(
            day.label("day"),
            func.sum(LedgerItem.paid_merchandise_minor).label("amount"),
            func.count(func.distinct(CheckoutOrder.id)).label("orders"),
        )
        .select_from(LedgerItem)
        .join(CheckoutOrder, CheckoutOrder.id == LedgerItem.order_id)
        .join(OrderFulfilment, OrderFulfilment.order_id == CheckoutOrder.id)
        .where(*scope)
        .group_by(day)
    ).all()
    daily = {r.day: r for r in totals}
    total = sum(int(r.amount) for r in totals)
    count = sum(r.orders for r in totals)
    lines = db.execute(
        select(
            LedgerItem.terms,
            LedgerItem.quantity,
            LedgerItem.paid_merchandise_minor,
            CheckoutOrder.reference,
        )
        .join(CheckoutOrder, CheckoutOrder.id == LedgerItem.order_id)
        .join(OrderFulfilment, OrderFulfilment.order_id == CheckoutOrder.id)
        .where(*scope)
        .order_by(LedgerItem.paid_merchandise_minor.desc(), LedgerItem.id)
        .limit(5)
    )
    refunded = (
        select(func.coalesce(func.sum(AfterSaleSettlement.quantity), 0))
        .where(
            AfterSaleSettlement.item_id == LedgerItem.id,
            AfterSaleSettlement.outcome == "refunded",
        )
        .correlate(LedgerItem)
        .scalar_subquery()
    )
    goods = (
        select(LedgerItem.id)
        .where(LedgerItem.order_id == CheckoutOrder.id, LedgerItem.quantity > refunded)
        .correlate(CheckoutOrder)
        .exists()
    )
    handed = (
        select(LifecycleEvent.id)
        .where(
            LifecycleEvent.order_id == CheckoutOrder.id,
            LifecycleEvent.kind == "handover_verified",
        )
        .correlate(CheckoutOrder)
        .exists()
    )
    queue = lambda *conditions: db.scalar(
        select(func.count())
        .select_from(CheckoutOrder)
        .join(OrderFulfilment, OrderFulfilment.order_id == CheckoutOrder.id)
        .where(
            CheckoutOrder.store_id == store.id,
            CheckoutOrder.status == "paid",
            goods,
            ~handed,
            *conditions,
        )
    )
    settled = (
        select(AfterSaleSettlement.id)
        .where(
            AfterSaleSettlement.source_kind == "dispute",
            AfterSaleSettlement.source_id == DisputeItem.case_id,
            AfterSaleSettlement.item_id == DisputeItem.item_id,
        )
        .correlate(DisputeItem)
        .exists()
    )
    disputed = db.scalar(
        select(func.count(func.distinct(DisputeCase.order_id)))
        .join(DisputeItem, DisputeItem.case_id == DisputeCase.id)
        .where(DisputeCase.store_id == store.id, ~settled)
    )
    reviews = db.scalar(
        select(func.count())
        .select_from(SellerReview)
        .join(NegotiationSession, NegotiationSession.id == SellerReview.negotiation_id)
        .join(Conversation, Conversation.id == NegotiationSession.conversation_id)
        .where(Conversation.store_id == store.id, SellerReview.state == "pending")
    )
    active = db.scalar(
        select(func.count())
        .select_from(NegotiationSession)
        .join(Conversation, Conversation.id == NegotiationSession.conversation_id)
        .where(
            Conversation.store_id == store.id,
            NegotiationSession.state == "open",
            NegotiationSession.controller == "pricepal",
        )
    )
    attention_summary = attention.summary(
        db, store, now=now, goods=goods, handed=handed
    )
    return {
        "attention": attention_summary,
        "timezone": reporting_timezone,
        "generated_at": now,
        "starts_at": start,
        "ends_at": now,
        "days": days,
        "basis": "paid_merchandise_before_refunds_excluding_delivery_and_charges",
        "total_minor": str(total),
        "order_count": count,
        "average_minor": str((total + count // 2) // count if count else 0),
        "series": [
            {
                "date": (first + timedelta(days=i)).isoformat(),
                "total_minor": str(int(daily[first + timedelta(days=i)].amount))
                if first + timedelta(days=i) in daily
                else "0",
                "order_count": daily[first + timedelta(days=i)].orders
                if first + timedelta(days=i) in daily
                else 0,
            }
            for i in range(days)
        ],
        "top_lines": [
            {
                "name": r.terms["selection"]["product_name"],
                "reference": r.reference,
                "quantity": text(r.quantity),
                "unit": r.terms["selection"]["unit_name"],
                "totalMinor": str(r.paid_merchandise_minor),
            }
            for r in lines
        ],
        "queues": {
            "awaiting_fulfilment": queue(
                OrderFulfilment.state.in_(["preparing", "packed"])
            ),
            "in_progress": queue(OrderFulfilment.state == "dispatched"),
            "disputed": disputed,
        },
        "marts": {
            "pending_seller_decisions": reviews,
            "open_assistant_sessions": active,
        },
    }

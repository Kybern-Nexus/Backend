"""Scoped synthetic scheduled-work cleanup; never imported by runtime code."""

from sqlalchemy import select, delete, cast, String
from api.modules.commerce.order_models import CheckoutOrder
from api.infrastructure.jobs.models import (
    OutboxEvent,
    InboxReceipt,
    WorkReplayAudit,
    PersistedDeadline,
)


def clear_receipt_work(db, buyer_ids):
    assert db.bind.url.database == "backend_verify"
    clear_refund_work(db, buyer_ids)
    clear_payout_work(db, buyer_ids)
    clear_release_work(db, buyer_ids)
    from verification.notification_cleanup import cleanup_sources
    from api.modules.notifications.events import SOURCE_EVENTS

    notification_orders = select(cast(CheckoutOrder.id, String)).where(
        CheckoutOrder.buyer_id.in_(buyer_ids)
    )
    source_ids = list(
        db.scalars(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type.in_(SOURCE_EVENTS),
                OutboxEvent.refs["order_id"].astext.in_(notification_orders),
            )
        )
    )
    cleanup_sources(db, source_ids)
    orders = select(cast(CheckoutOrder.id, String)).where(
        CheckoutOrder.buyer_id.in_(buyer_ids)
    )
    events = select(OutboxEvent.id).where(
        OutboxEvent.event_type.in_(
            [
                "commerce.release.review",
                "commerce.cancellation.expire",
                "commerce.dispute.escalate",
                "commerce.dispute.review_due",
                "commerce.refund.prepare",
                "commerce.refund.stock",
                "commerce.return.confirmation_due",
                "commerce.receipt.remind_first",
                "commerce.receipt.remind_final",
            ]
        ),
        OutboxEvent.refs["order_id"].astext.in_(orders),
    )
    db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
    db.execute(delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events)))
    db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
    db.execute(
        delete(PersistedDeadline).where(
            PersistedDeadline.event_type.in_(
                [
                    "commerce.release.review",
                    "commerce.cancellation.expire",
                    "commerce.dispute.escalate",
                    "commerce.dispute.review_due",
                    "commerce.refund.prepare",
                    "commerce.refund.stock",
                    "commerce.return.confirmation_due",
                    "commerce.receipt.remind_first",
                    "commerce.receipt.remind_final",
                ]
            ),
            PersistedDeadline.refs["order_id"].astext.in_(orders),
        )
    )


def clear_payout_work(db, buyer_ids):
    from api.modules.commerce.payout_models import PayoutRequest, PayoutAllocation
    from api.modules.commerce.ledger_models import LedgerItem

    orders = select(CheckoutOrder.id).where(CheckoutOrder.buyer_id.in_(buyer_ids))
    payouts = (
        select(cast(PayoutRequest.id, String))
        .join(PayoutAllocation, PayoutAllocation.payout_id == PayoutRequest.id)
        .join(LedgerItem, LedgerItem.id == PayoutAllocation.item_id)
        .where(LedgerItem.order_id.in_(orders))
    )
    from verification.notification_cleanup import cleanup_sources

    sources = list(
        db.scalars(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "notifications.payout_outcome",
                OutboxEvent.refs["payout_id"].astext.in_(payouts),
            )
        )
    )
    cleanup_sources(db, sources)
    events = select(OutboxEvent.id).where(
        OutboxEvent.event_type.in_(
            ["commerce.payout.execute", "commerce.payout.recover"]
        ),
        OutboxEvent.refs["payout_id"].astext.in_(payouts),
    )
    db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
    db.execute(delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events)))
    db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
    db.execute(
        delete(PersistedDeadline).where(
            PersistedDeadline.event_type == "commerce.payout.recover",
            PersistedDeadline.refs["payout_id"].astext.in_(payouts),
        )
    )


def clear_release_work(db, buyer_ids):
    from api.modules.commerce.orchestration_models import ReleaseIntent

    orders = select(CheckoutOrder.id).where(CheckoutOrder.buyer_id.in_(buyer_ids))
    intents = select(cast(ReleaseIntent.id, String)).where(
        ReleaseIntent.order_id.in_(orders)
    )
    events = select(OutboxEvent.id).where(
        OutboxEvent.event_type.in_(
            ["commerce.release.execute", "commerce.release.recover"]
        ),
        OutboxEvent.refs["intent_id"].astext.in_(intents),
    )
    db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
    db.execute(delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events)))
    db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
    db.execute(
        delete(PersistedDeadline).where(
            PersistedDeadline.event_type == "commerce.release.recover",
            PersistedDeadline.refs["intent_id"].astext.in_(intents),
        )
    )


def clear_refund_work(db, buyer_ids):
    from api.modules.commerce.after_sales_models import RefundOperation

    orders = select(CheckoutOrder.id).where(CheckoutOrder.buyer_id.in_(buyer_ids))
    refunds = select(cast(RefundOperation.id, String)).where(
        RefundOperation.order_id.in_(orders)
    )
    predicate = (
        OutboxEvent.event_type.in_(
            ["commerce.refund.execute", "commerce.refund.recover"]
        )
    ) & OutboxEvent.refs["refund_id"].astext.in_(refunds)
    events = select(OutboxEvent.id).where(predicate)
    db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
    db.execute(delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events)))
    db.execute(delete(OutboxEvent).where(predicate))
    db.execute(
        delete(PersistedDeadline).where(
            PersistedDeadline.event_type.in_(
                ["commerce.refund.execute", "commerce.refund.recover"]
            ),
            PersistedDeadline.refs["refund_id"].astext.in_(refunds),
        )
    )

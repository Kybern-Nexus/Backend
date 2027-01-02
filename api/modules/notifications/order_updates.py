"""Reference-only order updates; delivery is never payment, receipt or release authority."""

from uuid import UUID, uuid5

from sqlalchemy import select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.receipt_models import ReceiptConfirmation
from api.modules.commerce.shipment_models import (
    FulfilmentEvent,
    LifecycleEvent,
    OrderFulfilment,
)
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User

EVENTS = {
    "notifications.order_paid": (
        FulfilmentEvent,
        "fulfilment_event_id",
        "payment_confirmed",
    ),
    "notifications.order_dispatched": (
        FulfilmentEvent,
        "fulfilment_event_id",
        "dispatched",
    ),
    "notifications.order_pickup_ready": (LifecycleEvent, "lifecycle_event_id", "ready"),
    "notifications.order_handover_verified": (
        LifecycleEvent,
        "lifecycle_event_id",
        "handover_verified",
    ),
    "notifications.order_carrier_delivered": (
        LifecycleEvent,
        "lifecycle_event_id",
        "carrier_delivered",
    ),
    "notifications.order_receipt_confirmed": (ReceiptConfirmation, "receipt_id", None),
}


def publish(db, record):
    kind = next(
        (
            kind
            for kind, (model, _key, state) in EVENTS.items()
            if isinstance(record, model) and (state is None or record.kind == state)
        ),
        None,
    )
    if not kind:
        return None  # Packing/code generation are not buyer notifications.
    ident = uuid5(record.id, kind)
    existing = db.get(OutboxEvent, ident)
    return existing or jobs.enqueue(
        db,
        kind,
        {EVENTS[kind][1]: record.id, "order_id": record.order_id},
        event_id=ident,
    )


def context(db, event, now):
    from api.modules.commerce import receipts, shipments

    model, key, state = EVENTS[event.event_type]
    record = db.get(model, UUID(event.refs[key]))
    if not record or str(record.order_id) != event.refs.get("order_id"):
        return None
    occurred = (
        record.confirmed_at
        if isinstance(record, ReceiptConfirmation)
        else record.occurred_at
    )
    if occurred > now or (state is not None and record.kind != state):
        return None
    order = db.get(CheckoutOrder, record.order_id)
    fulfilment = db.get(OrderFulfilment, record.order_id)
    store = db.get(Store, order.store_id) if order else None
    scope = shipments.paid_scope(db, order) if order else None
    if not store or not fulfilment or not scope or fulfilment.attempt_id != scope[0].id:
        return None
    tracked = shipments.view(db, order, now=now)
    if tracked["payment_blocked"] or tracked["cancellation_requested"]:
        return None
    buyer, merchant = order.buyer_id, store.owner_id
    proof = receipts.receipt_evidence(db, order.id)
    if event.event_type == "notifications.order_paid":
        if fulfilment.state != "preparing" or proof or not tracked["eligible_items"]:
            return None
        recipients = [buyer, merchant]
        title, body = (
            "Payment confirmed for an order",
            "Payment was confirmed for an order. Open the order to review its current items and fulfilment terms. This does not mean funds have been released to the merchant.",
        )
    elif event.event_type == "notifications.order_dispatched":
        if fulfilment.method != "delivery" or fulfilment.state != "dispatched" or proof:
            return None
        recipients = [buyer]
        title, body = (
            "Merchant reported dispatch",
            "The merchant recorded handing an order to a carrier. Open the order for tracking and current details. Dispatch is not verified delivery or receipt confirmation.",
        )
        if record.data.get("source") == "carrier_verified":
            title, body = (
                "Courier collection reported",
                "Courier tracking reports collection has started. Open your order for each parcel’s progress. This does not confirm buyer receipt or release payment.",
            )
        else:
            from api.modules.shipping import local_partners

            local_info = local_partners.buyer_local_dispatch(db, order)
            if local_info is not None:
                partner_name = local_info.get("partner_name") or "your delivery rider"
                title, body = (
                    "Order on the way — get your delivery code ready",
                    f"Your order is on the way with {partner_name}. Open your order in MartsPlaza to get your 6-digit handover code ready — the rider will ask for it at delivery, then ask you to tap Confirm Receipt.",
                )
    elif event.event_type == "notifications.order_pickup_ready":
        if (
            fulfilment.method != "pickup"
            or fulfilment.state != "packed"
            or proof
            or tracked["pickup_ready_notified"]
            or tracked["packing_scope_changed"]
            or tracked["dispatch_waiting_for_decision"]
            or tracked["dispatch_waiting_for_refund"]
            or not tracked["eligible_items"]
        ):
            return None
        recipients = [buyer]
        title, body = (
            "Order ready for pickup",
            "The merchant marked an order ready for pickup. Open the order to review the current collection details and acknowledge the notice. This notification does not acknowledge it for you.",
        )
    elif event.event_type == "notifications.order_carrier_delivered":
        if (
            not proof
            or proof.id != record.id
            or not any(
                receipts.remaining(db, item) > 0
                for item in db.scalars(
                    select(LedgerItem).where(LedgerItem.order_id == order.id)
                )
            )
        ):
            return None
        recipients = [buyer]
        title, body = (
            "Courier marked your order delivered",
            (
                "Please confirm the items you received or report a problem from your order. "
                "If the seller requests payment release, MartsPlaza will notify you. "
                "Courier delivery alone does not start the response period or release payment."
            ),
        )
    elif event.event_type == "notifications.order_handover_verified":
        if not proof or proof.id != record.id:
            return None
        recipients = [buyer, merchant]
        title, body = (
            "Verified handover recorded",
            "Verified handover was recorded for an order. Open it to review item receipt and report problems. Handover does not confirm product quality or release funds.",
        )
    else:
        if (
            not proof
            or record.handover_id != proof.id
            or record.buyer_id != buyer
            or occurred < proof.occurred_at
        ):
            return None
        recipients = [merchant]
        title, body = (
            "Buyer receipt confirmation recorded",
            "The buyer confirmed receipt for selected item quantities. Open the order for current confirmation and dispute details. This notification does not mean a payout or release has completed.",
        )
    # Paid historical orders remain readable by their buyer even if a storefront
    # is suspended. Only current, accessible merchant workspaces receive links.
    owner = db.get(User, merchant)
    merchant_access = bool(
        owner
        and owner.role == RoleType.MERCHANT
        and not store.deleted_at
        and store.store_status == StoreStatus.ACTIVE
    )
    recipients = list(
        dict.fromkeys(
            ident for ident in recipients if ident == buyer or merchant_access
        )
    )
    buyer_href = (
        f"/orders/{order.id}?verify_receipt=1"
        if event.event_type == "notifications.order_carrier_delivered"
        else f"/orders/{order.id}"
    )
    hrefs = {
        ident: buyer_href if ident == buyer else f"/seller/orders/{order.id}"
        for ident in recipients
    }
    return recipients, title, body, hrefs

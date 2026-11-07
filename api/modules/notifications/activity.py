"""Atomic bridge from allowlisted immutable domain facts to reference-only alerts.

Mapper listeners use the existing transaction connection, never a second session
or external I/O. Core inserts preserve caller/savepoint rollback and avoid adding
ORM objects while SQLAlchemy is flushing. Raw SQL imports are not event producers.
"""

from uuid import UUID, uuid5

from sqlalchemy import event, select
from sqlalchemy.dialects.postgresql import insert

from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.infrastructure.jobs.service import configured_policy, envelope
from api.infrastructure.telemetry import current_parent
from api.modules.commerce.after_sales_models import RefundOperation, RefundReceipt
from api.modules.commerce.cancellation_models import (
    CancellationDecision,
    RequestCancellation,
)
from api.modules.commerce.dispute_models import DisputeCase, DisputeEntry
from api.modules.commerce.execution_models import ItemRelease, ItemReleaseReceipt
from api.modules.commerce.human_models import DisputeHumanEvent
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payout_models import PayoutReceipt, PayoutRequest
from api.modules.commerce.reservation_models import (
    StockReservation,
    StockReservationEvent,
)
from api.modules.commerce.resolution_models import (
    ResolutionAcceptance,
    ResolutionProposal,
)
from api.modules.commerce.return_models import ReturnEvent
from api.modules.commerce.shipment_models import LifecycleEvent
from api.modules.conversations.models import Conversation, NegotiationSession
from api.modules.offers.models import Agreement, Offer
from api.modules.support.models import (
    StaffAssignment,
    StaffAudit,
    StaffGrant,
    StaffWork,
)
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.v1.app.store.models.store_model import Store

MODELS = {
    "notifications.cancellation_requested": RequestCancellation,
    "notifications.cancellation_updated": CancellationDecision,
    "notifications.case_activity": DisputeEntry,
    "notifications.return_activity": ReturnEvent,
    "notifications.human_case_activity": DisputeHumanEvent,
    "notifications.resolution_proposed": ResolutionProposal,
    "notifications.resolution_accepted": ResolutionAcceptance,
    "notifications.fulfilment_decision": LifecycleEvent,
    "notifications.refund_outcome": RefundReceipt,
    "notifications.release_recorded": ItemReleaseReceipt,
    "notifications.payout_outcome": PayoutReceipt,
    "notifications.reservation_expired": StockReservationEvent,
    "notifications.support_assignment": StaffAudit,
}
OFFER_EXPIRY = "notifications.offer_expired"
SOURCE_EVENTS = {*MODELS, OFFER_EXPIRY}


def eligible_record(row):
    if isinstance(row, LifecycleEvent):
        return row.kind in {
            "extension_proposed",
            "extension_accepted",
            "extension_declined",
            "cancel_requested",
        }
    if isinstance(row, StockReservationEvent):
        return row.kind == "expired"
    if isinstance(row, StaffAudit):
        return row.event in {"case_assigned", "work_assigned"}
    if isinstance(row, RefundReceipt):
        return row.outcome in {"succeeded", "failed"}
    if isinstance(row, PayoutReceipt):
        return row.outcome in {"succeeded", "failed", "reversed"}
    return True


def capture(_mapper, connection, row):
    if not eligible_record(row):
        return
    kind = next(key for key, model in MODELS.items() if isinstance(row, model))
    refs = {"record_id": row.id}
    order_id = getattr(row, "order_id", None)
    if getattr(row, "case_id", None):
        order_id = connection.scalar(
            select(DisputeCase.order_id).where(DisputeCase.id == row.case_id)
        )
    elif isinstance(row, CancellationDecision):
        order_id = connection.scalar(
            select(RequestCancellation.order_id).where(
                RequestCancellation.id == row.request_id
            )
        )
    elif isinstance(row, RefundReceipt):
        order_id = connection.scalar(
            select(RefundOperation.order_id).where(
                RefundOperation.id == row.operation_id
            )
        )
    elif isinstance(row, ItemReleaseReceipt):
        order_id = connection.scalar(
            select(ItemRelease.order_id).where(ItemRelease.id == row.release_id)
        )
    elif isinstance(row, PayoutReceipt):
        refs["payout_id"] = row.payout_id
    elif isinstance(row, StockReservationEvent):
        refs["negotiation_id"] = connection.scalar(
            select(Agreement.negotiation_id)
            .join(StockReservation, StockReservation.agreement_id == Agreement.id)
            .where(StockReservation.id == row.reservation_id)
        )
    elif isinstance(row, StaffAudit):
        refs["staff_id"] = row.user_id
    if order_id:
        refs["order_id"] = order_id
    connection.execute(
        insert(OutboxEvent)
        .values(
            id=uuid5(row.id, kind),
            event_type=kind,
            refs=envelope(kind, refs),
            traceparent=current_parent(),
            available_at=utcnow(),
            max_attempts=configured_policy().max_handler_attempts,
        )
        .on_conflict_do_nothing()
    )


def schedule_offer_expiry(_mapper, connection, row):
    ident = uuid5(row.id, OFFER_EXPIRY)
    connection.execute(
        insert(PersistedDeadline)
        .values(
            id=ident,
            event_id=ident,
            event_type=OFFER_EXPIRY,
            refs=envelope(
                OFFER_EXPIRY, {"offer_id": row.id, "negotiation_id": row.negotiation_id}
            ),
            traceparent=current_parent(),
            due_at=row.expires_at,
        )
        .on_conflict_do_nothing()
    )


def register():
    for model in MODELS.values():
        if not event.contains(model, "after_insert", capture):
            event.listen(model, "after_insert", capture)
    if not event.contains(Offer, "after_insert", schedule_offer_expiry):
        event.listen(Offer, "after_insert", schedule_offer_expiry)


def merchant(db, store):
    from api.modules.notifications.events import recipient

    user = recipient(db, store.owner_id)
    return (
        user
        and user.role == RoleType.MERCHANT
        and not store.deleted_at
        and store.store_status == StoreStatus.ACTIVE
    )


def context(db, source, now):
    if (
        source.event_type == OFFER_EXPIRY
        or source.event_type == "notifications.reservation_expired"
    ):
        return deal_context(db, source, now)
    model = MODELS[source.event_type]
    row = db.get(model, UUID(source.refs["record_id"]))
    if not row or not eligible_record(row):
        return None
    stamp = next(
        (
            getattr(row, key, None)
            for key in (
                "occurred_at",
                "requested_at",
                "created_at",
                "observed_at",
                "recorded_at",
            )
            if getattr(row, key, None)
        ),
        None,
    )
    if stamp and stamp > now:
        return None
    if isinstance(row, StaffAudit):
        return staff_context(db, row, source)
    if isinstance(row, PayoutReceipt):
        payout = db.get(PayoutRequest, row.payout_id)
        if (
            not payout
            or str(payout.id) != source.refs.get("payout_id")
            or payout.state != row.outcome
        ):
            return None
        store = db.get(Store, payout.store_id)
        if not store or not merchant(db, store):
            return None
        return (
            [store.owner_id],
            "Withdrawal status updated",
            "Your withdrawal has an update. Open your merchant account to see its current status and any issue that needs attention.",
            "/seller/payouts",
        )
    actor = getattr(row, "actor_id", None)
    case = None
    order_id = getattr(row, "order_id", None)
    if getattr(row, "case_id", None):
        case = db.get(DisputeCase, row.case_id)
        order_id = case.order_id if case else None
    if isinstance(row, CancellationDecision):
        request = db.get(RequestCancellation, row.request_id)
        order_id = request.order_id if request else None
    if isinstance(row, RefundReceipt):
        operation = db.get(RefundOperation, row.operation_id)
        if not operation or operation.state != row.outcome:
            return None
        order_id = operation.order_id
    if isinstance(row, ItemReleaseReceipt):
        release = db.get(ItemRelease, row.release_id)
        order_id = release.order_id if release else None
    if not order_id or str(order_id) != source.refs.get("order_id"):
        return None
    order = db.get(CheckoutOrder, order_id)
    store = db.get(Store, order.store_id) if order else None
    if not store or (
        case and (case.buyer_id != order.buyer_id or case.store_id != order.store_id)
    ):
        return None
    recipients = [order.buyer_id] + ([store.owner_id] if merchant(db, store) else [])
    if isinstance(row, RequestCancellation):
        if row.buyer_id != order.buyer_id:
            return None
        recipients = [ident for ident in recipients if ident != order.buyer_id]
    elif actor:
        recipients = [ident for ident in recipients if ident != actor]
    if isinstance(row, LifecycleEvent):
        from api.modules.commerce import shipments

        tracked = shipments.view(db, order, now=now)
        if not tracked or tracked["handover_verified"]:
            return None
        if row.kind == "extension_proposed" and (
            not tracked["extension"] or tracked["extension"]["status"] != "pending"
        ):
            return None
        recipients = (
            [order.buyer_id]
            if row.kind == "extension_proposed"
            else ([store.owner_id] if merchant(db, store) else [])
        )
    title = {
        "notifications.cancellation_requested": "Cancellation requested",
        "notifications.cancellation_updated": "Cancellation decision recorded",
        "notifications.case_activity": "Case activity to review",
        "notifications.return_activity": "Return activity to review",
        "notifications.human_case_activity": "Human case review updated",
        "notifications.resolution_proposed": "Case resolution proposed",
        "notifications.resolution_accepted": "Case resolution agreed",
        "notifications.fulfilment_decision": "Fulfilment decision to review",
    }.get(source.event_type, "Order activity to review")
    body = "An order, cancellation, return or case has an update. Open the order to review its current status, deadlines and any action needed."
    if isinstance(row, (RefundReceipt, ItemReleaseReceipt)):
        title, body = (
            "Order payment updated",
            "There is an update to a refund or payment release for an order. Open the order to see its current status.",
        )
    hrefs = {
        ident: f"/orders/{order.id}"
        if ident == order.buyer_id
        else f"/seller/orders/{order.id}"
        for ident in dict.fromkeys(recipients)
    }
    return list(hrefs), title, body, hrefs


def deal_context(db, source, now):
    if source.event_type == OFFER_EXPIRY:
        row = db.get(Offer, UUID(source.refs["offer_id"]))
        if not row or row.expires_at > now:
            return None
        neg_id = row.negotiation_id
        # A superseding offer or accepted agreement makes an expiry prompt stale.
        if db.scalar(
            select(Offer.id)
            .where(Offer.negotiation_id == neg_id, Offer.created_at > row.created_at)
            .limit(1)
        ) or db.scalar(select(Agreement.id).where(Agreement.offer_id == row.id)):
            return None
    else:
        record = db.get(StockReservationEvent, UUID(source.refs["record_id"]))
        reservation = (
            db.get(StockReservation, record.reservation_id) if record else None
        )
        if (
            not reservation
            or record.kind != "expired"
            or reservation.state != "expired"
            or reservation.expires_at > now
        ):
            return None
        agreement = db.get(Agreement, reservation.agreement_id)
        neg_id = agreement.negotiation_id if agreement else None
    neg = db.get(NegotiationSession, neg_id) if neg_id else None
    conv = db.get(Conversation, neg.conversation_id) if neg else None
    store = db.get(Store, conv.store_id) if conv else None
    if (
        not store
        or str(neg_id) != source.refs.get("negotiation_id")
        or store.deleted_at
        or store.store_status != StoreStatus.ACTIVE
    ):
        return None
    if source.event_type == OFFER_EXPIRY and neg.state != "open":
        return None
    return (
        [conv.buyer_id],
        "Deal timing updated",
        "An offer or reservation has expired. Open the store conversation to check current prices and availability.",
        f"/messages?conversation_id={conv.id}",
    )


def staff_context(db, row, source):
    if str(row.user_id) != source.refs.get("staff_id"):
        return None
    grant = db.get(StaffGrant, row.user_id)
    if not grant or grant.state != "active":
        return None
    if row.event == "case_assigned":
        ident = UUID(row.facts["case_id"])
        assignment = db.get(StaffAssignment, (row.user_id, ident))
        case = db.get(DisputeCase, ident)
        store = db.get(Store, case.store_id) if case else None
        if (
            not assignment
            or assignment.revoked_at
            or not case
            or not store
            or row.user_id in {case.buyer_id, store.owner_id}
            or "cases.read" not in grant.permissions
        ):
            return None
    else:
        work = db.scalar(
            select(StaffWork).where(StaffWork.reference == row.facts["reference"])
        )
        from api.modules.support.work import conflict, permission

        if (
            not work
            or work.assigned_id != row.user_id
            or permission(work) not in grant.permissions
            or conflict(db, work, row.user_id)
        ):
            return None
    return (
        [row.user_id],
        "Support assignment updated",
        "You have a new support assignment. Open support to review it. You may be asked to verify your sign-in.",
        "/support",
    )

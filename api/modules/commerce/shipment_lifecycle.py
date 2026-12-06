"""Order-locked readiness, explicit deadline decisions and buyer-held physical proof.

No provider calls, money movement or quality acceptance. Codes are never persisted
in plaintext and invalid attempts are committed by the HTTP boundary.
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed
from api.v1.utils.config import settings

from .ledger import digest
from .order_models import CheckoutOrder
from .service import reject
from .shipment_models import (
    FulfilmentControl,
    FulfilmentEvent,
    LifecycleEvent,
    OrderFulfilment,
)


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    expected_revision: Annotated[int, Field(strict=True, ge=0)]
    expected_scope_version: UUID | None = None


class Extension(Command):
    until: AwareDatetime
    reason: str = Field(min_length=3, max_length=500)


class Decision(Command):
    accept: Annotated[bool, Field(strict=True)]


class Handover(Command):
    code: str = Field(pattern=r"^[0-9]{8}$")


def events(db, order_id):
    return list(
        db.scalars(
            select(LifecycleEvent)
            .where(LifecycleEvent.order_id == order_id)
            .order_by(LifecycleEvent.sequence)
        )
    )


def snapshot(db, order, row, *, now=None):
    now = now or utcnow()
    history = events(db, order.id)
    control = db.get(FulfilmentControl, order.id)
    ready = notice = handover = delivery = None
    extension = None
    effective = row.action_due_at
    cancelled = False
    for event in history:
        if event.kind == "ready":
            ready = event.occurred_at
        elif event.kind == "notice":
            notice = event.occurred_at
            effective = notice + timedelta(days=7)
        elif event.kind == "extension_proposed":
            extension = {**event.data, "status": "pending"}
        elif event.kind in {"extension_accepted", "extension_declined"}:
            extension = {
                **event.data,
                "status": "accepted"
                if event.kind == "extension_accepted"
                else "declined",
            }
            if event.kind == "extension_accepted":
                effective = datetime.fromisoformat(event.data["until"])
        elif event.kind == "cancel_requested":
            cancelled = True
        elif event.kind == "carrier_delivered":
            delivery = event.occurred_at
        elif event.kind == "handover_verified":
            handover = event.occurred_at
    if (
        extension
        and extension["status"] == "pending"
        and datetime.fromisoformat(extension["until"]) <= now
    ):
        extension = {**extension, "status": "expired"}
    # Readiness stops the preparation clock; collection starts only on buyer acknowledgment.
    deadline_applies = (
        not handover
        and not cancelled
        and (bool(notice) or (not ready and row.state != "dispatched"))
    )
    overdue = bool(deadline_applies and effective <= now)
    from .receipts import uses_provider_release_request

    local_release_clock = bool(handover) and not uses_provider_release_request(
        db, order.id
    )
    return {
        "lifecycle_revision": control.revision if control else 0,
        "pickup_ready_at": ready,
        "ready_notice_pending": bool(ready and not notice and not cancelled),
        "pickup_ready_notified": bool(notice),
        "collection_deadline": effective if notice else None,
        "collection_reminder_due": bool(
            notice
            and not handover
            and not cancelled
            and effective - timedelta(days=2) <= now < effective
        ),
        "effective_due_at": effective,
        "extension": extension,
        "cancellation_requested": cancelled,
        "refund_execution_pending": cancelled,
        "handover_verified": bool(handover),
        "carrier_delivery_reported": bool(delivery),
        "carrier_delivered_at": delivery,
        "handover_at": handover,
        "confirmation_due_at": handover + timedelta(days=3)
        if local_release_clock
        else None,
        "release_clock_started": local_release_clock,
        "deadline_missed": overdue,
        "buyer_decision_required": not cancelled
        and not handover
        and (overdue or bool(extension and extension["status"] == "pending")),
        "lifecycle_timeline": [
            {
                "kind": e.kind,
                "occurred_at": e.occurred_at,
                "source": "carrier_reported"
                if e.kind == "carrier_delivered"
                else "buyer_confirmed"
                if e.kind
                in {
                    "notice",
                    "extension_accepted",
                    "extension_declined",
                    "handover_verified",
                }
                else "merchant_reported",
                **({"until": e.data["until"]} if "until" in e.data else {}),
            }
            for e in history
            if e.kind != "code_issued"
        ],
    }


def decorate(db, order, row, result, *, now=None):
    result.update(snapshot(db, order, row, now=now))
    result["timeline"] += result.pop("lifecycle_timeline")
    result["timeline"].sort(key=lambda e: e["occurred_at"])
    actions, buyer_actions = [], []
    if row.method == "pickup":
        from .pickup_hours import read

        result["pickup_hours"] = read(db, order, now=now or utcnow())
    if (
        not result["payment_blocked"]
        and not result["cancellation_requested"]
        and not result["handover_verified"]
    ):
        if not result["deadline_missed"]:
            if row.state == "preparing":
                actions.append("pack")
            elif row.state == "packed" and row.method == "delivery":
                actions.append("dispatch")
            if (
                row.method == "pickup"
                and row.state == "packed"
                and not result["pickup_ready_at"]
            ):
                actions.append("ready")
        pending = result["extension"] and result["extension"]["status"] == "pending"
        if result["deadline_missed"]:
            if not pending:
                actions.append("extension")
            if result["collection_deadline"]:
                actions.append("cancel")
            else:
                buyer_actions.append("cancel")
        if pending:
            buyer_actions.append("accept_extension")
        if result["ready_notice_pending"]:
            buyer_actions.append("notice")
        eligible = row.method == "pickup" and result["pickup_ready_notified"]
        if (
            eligible
            and not result["deadline_missed"]
            and (row.method != "pickup" or result["pickup_hours"]["state"] == "open")
        ):
            buyer_actions.append("code")
            actions.append("handover")
    result["actions"] = actions
    result["buyer_actions"] = buyer_actions
    result["merchant_actions_available"] = bool(actions)
    return result


def code_hash(order_id, code):
    return hmac.new(
        settings.SECRET_KEY.get_secret_value().encode(),
        f"fulfilment-handover-v1:{order_id}:{code}".encode(),
        hashlib.sha256,
    ).hexdigest()


@observed("fulfilment.lifecycle")
def perform(db, user, order_id, kind, command, *, merchant=False, now=None):
    from . import shipments

    now = now or utcnow()
    condition = [CheckoutOrder.id == order_id]
    if merchant:
        condition.append(
            CheckoutOrder.store_id == shipments.merchant_store(db, user).id
        )
    else:
        condition.append(CheckoutOrder.buyer_id == user.id)
    order = db.scalar(
        select(CheckoutOrder)
        .where(*condition)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    row = db.get(OrderFulfilment, order_id) if order else None
    if not row:
        reject("Order unavailable", 404)
    control = db.get(FulfilmentControl, order_id)
    if not control:
        control = FulfilmentControl(order_id=order_id, revision=0, failed_attempts=0)
        db.add(control)
        db.flush()
    # Secret input is not included in persisted fingerprints, logs or audit payloads.
    payload = command.model_dump(mode="json", exclude_none=True)
    if kind == "handover":
        payload["code"] = code_hash(order_id, command.code)
    fingerprint = digest({"kind": kind, **payload})
    old = db.scalar(
        select(LifecycleEvent).where(
            LifecycleEvent.order_id == order_id,
            LifecycleEvent.client_id == command.client_id,
        )
    )
    if old:
        if old.fingerprint != fingerprint:
            reject("This fulfilment command changed")
        if kind == "code":
            reject("Code already issued. Request a new code to replace it.")
        return {"tracking": shipments.view(db, order, now=now)}
    tracked = shipments.view(db, order, now=now)
    if (
        kind in {"code", "handover"}
        and row.method == "pickup"
        and tracked["pickup_hours"]["state"] != "open"
    ):
        reject(
            "Pickup codes and collection are available only during the store’s listed opening hours."
        )
    if row.method == "delivery" and kind in {"code", "handover"}:
        reject(
            "Courier delivery handover requires an integrated rider verification channel"
        )
    allowed = tracked["actions" if merchant else "buyer_actions"]
    action = {
        "extension_proposed": "extension",
        "extension_decision": "accept_extension",
        "cancel_requested": "cancel",
    }.get(kind, kind)
    if action not in allowed:
        reject("This fulfilment action is not available at the current stage")
    if command.expected_revision != control.revision:
        reject("Fulfilment changed. Refresh the order.")
    history = events(db, order_id)
    latest_stage = db.scalar(
        select(func.max(FulfilmentEvent.occurred_at)).where(
            FulfilmentEvent.order_id == order_id
        )
    )
    if (
        now < row.paid_at
        or (latest_stage and now < latest_stage)
        or any(e.occurred_at > now for e in history)
    ):
        reject("Fulfilment activity cannot precede its recorded history")
    from . import fulfilment_scope

    planned = fulfilment_scope.plan(db, order, now=now)
    if kind in ("ready", "notice", "code", "handover"):
        fulfilment_scope.validate(planned, command, physical=True)
        if not fulfilment_scope.matches(db, order, planned):
            reject("The merchant must review the changed packed quantities")
    packed = fulfilment_scope.latest(db, order_id)
    if packed and now < packed.occurred_at:
        reject("Fulfilment cannot precede its packing review")
    packing_id = str(packed.id) if packed else None
    issued = next(
        (entry for entry in reversed(history) if entry.kind == "code_issued"), None
    )
    code_scope_matches = bool(
        issued
        and issued.data.get("packing_id") == packing_id
        and (
            issued.data.get("scope_version") == planned["scope_version"]
            or (issued.data.get("scope_version") is None and not planned["partial"])
        )
    )
    data = {}
    event_kind = kind
    result = None
    if kind == "extension_proposed":
        if command.until <= now or command.until > now + timedelta(days=7):
            reject("Propose a future deadline within seven days")
        data = {"until": command.until.isoformat(), "reason": command.reason}
    elif kind == "extension_decision":
        data = {k: tracked["extension"][k] for k in ["until", "reason"]}
        if command.accept and datetime.fromisoformat(data["until"]) <= now:
            reject("That proposed deadline has passed; request a new proposal")
        event_kind = "extension_accepted" if command.accept else "extension_declined"
    elif kind == "cancel_requested":
        data = {
            "actor": "merchant" if merchant else "buyer",
            "reason": "collection_overdue"
            if tracked["collection_deadline"]
            else "preparation_overdue",
            "refund_state": "execution_pending",
        }
        control.code_digest = None
    elif kind == "code":
        if (
            code_scope_matches
            and control.code_issued_at
            and now < control.code_issued_at + timedelta(seconds=60)
        ):
            reject("Wait one minute before replacing the handover code", 429)
        code = f"{secrets.randbelow(100000000):08d}"
        control.code_digest = code_hash(order_id, code)
        control.code_expires_at = now + timedelta(minutes=15)
        if row.method == "pickup":
            control.code_expires_at = min(
                control.code_expires_at, tracked["pickup_hours"]["closes_at"]
            )
        control.code_issued_at = now
        # Rotation never resets a merchant's verification budget.
        event_kind = "code_issued"
        data = {"scope_version": planned["scope_version"], "packing_id": packing_id}
        result = {"code": code, "expires_at": control.code_expires_at}
    elif kind == "handover":
        if control.verify_locked_until and control.verify_locked_until > now:
            return {
                "error": "Too many handover attempts. Wait fifteen minutes.",
                "status": 429,
            }
        if (
            not code_scope_matches
            or not control.code_digest
            or not control.code_expires_at
            or control.code_expires_at <= now
            or not hmac.compare_digest(
                control.code_digest, code_hash(order_id, command.code)
            )
        ):
            control.failed_attempts += 1
            if control.failed_attempts >= 5:
                control.verify_locked_until = now + timedelta(minutes=15)
                control.failed_attempts = 0
            db.flush()
            return {"error": "Invalid or expired handover code", "status": 400}
        control.code_digest = None
        # Exact paid item linkage: all and only this fulfilment's immutable item scope.
        data = {
            "item_ids": list(planned["item_quantities"]),
            "item_quantities": planned["item_quantities"],
            "scope_version": planned["scope_version"],
            "quality_accepted": False,
            "funds_released": False,
        }
        event_kind = "handover_verified"
    control.revision += 1
    event = LifecycleEvent(
        order_id=order_id,
        client_id=command.client_id,
        sequence=control.revision,
        kind=event_kind,
        fingerprint=fingerprint,
        data=data,
        occurred_at=now,
    )
    db.add(event)
    db.flush()
    from api.modules.notifications.order_updates import publish

    publish(db, event)
    if event_kind == "handover_verified":
        from . import receipts

        receipts.schedule_handover(db, receipts.handover(db, order_id))
    elif event_kind == "cancel_requested":
        from .deadline_refunds import ensure
        from .refund_execution import enqueue

        ensure(db, order, now=now)
        enqueue(db, order.id, command.client_id)
    return result or {"tracking": shipments.view(db, order, now=now)}

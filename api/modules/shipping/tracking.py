"""Signed durable notifications trigger canonical reads, never delivery authority."""

import hashlib
import hmac
import json
import re
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select, text, or_

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.infrastructure.telemetry import observed_async
from . import booking, crypto, service
from .models import (
    ShippingBooking as Booking,
    ShippingTrackingCursor as Cursor,
    ShippingWebhookIntake as Intake,
)

EVENT = "shipping.track"
EVENTS = {
    "shipment.label.created",
    "shipment.status.changed",
    "shipment.cancelled",
    "shipment.sla.updated",
    "shipment.waybill.updated",
    "shipment.snapshot",
}


class InvalidNotification(ValueError):
    def __init__(self, reason="payload_invalid"):
        self.reason = (
            reason
            if reason
            in {
                "signature_format",
                "signature_mismatch",
                "body_invalid",
                "payload_invalid",
            }
            else "payload_invalid"
        )
        super().__init__("Invalid shipping notification")


def configure(config):
    service.configure(config)
    if not config.SHIPPING_TRACKING_ENABLED:
        raise ValueError("Shipping tracking is disabled")


def unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise InvalidNotification("Duplicate JSON key")
        value[key] = item
    return value


def invalid(value):
    raise InvalidNotification("Invalid JSON constant")


def authenticate(raw, signature, config):
    if not config.SHIPPING_WEBHOOK_ENABLED:
        raise ValueError("Shipping webhooks are disabled")
    configure(config)
    try:
        if not isinstance(raw, bytes) or not 0 < len(raw) <= 65536:
            raise InvalidNotification("body_invalid")
        if not isinstance(signature, str) or not re.fullmatch(
            r"[a-fA-F0-9]{128}", signature
        ):
            raise InvalidNotification("signature_format")
        expected = hmac.new(
            config.SHIPBUBBLE_API_KEY.get_secret_value().encode(), raw, hashlib.sha512
        ).hexdigest()
        if not hmac.compare_digest(expected, signature.lower()):
            raise InvalidNotification("signature_mismatch")
        payload = json.loads(
            raw, object_pairs_hook=unique, parse_float=Decimal, parse_constant=invalid
        )
        if not isinstance(payload, dict):
            raise InvalidNotification()
        event = payload.get("event")
        if event is None:
            # The documented simulator sends signed shipment snapshots without an event.
            # They are refresh hints only, in either configured provider environment.
            if not booking.reference(payload.get("order_id")) or payload.get(
                "status"
            ) not in {
                "pending",
                "confirmed",
                "picked_up",
                "in_transit",
                "completed",
                "delivered",
                "cancelled",
                "canceled",
                "failed",
                "returned",
            }:
                raise InvalidNotification()
        elif not isinstance(event, str) or not re.fullmatch(
            r"[a-z][a-z0-9_.]{1,95}", event
        ):
            raise InvalidNotification()
        return payload
    except InvalidNotification:
        raise
    except (ValueError, TypeError, RecursionError):
        raise InvalidNotification("Invalid shipping notification") from None


def queue(db, cursor, now):
    if cursor.event_id:
        event = db.get(OutboxEvent, cursor.event_id)
        if event and event.status in {"pending", "published"}:
            return
    event = jobs.enqueue(db, EVENT, {"booking_id": cursor.booking_id}, now=now)
    db.flush([event])
    cursor.event_id = event.id
    cursor.state = "queued"


def wake(db, row, config, now):
    # Serialize creation under the existing booking row, including webhook/poll races.
    row = db.get(Booking, row.id, with_for_update=True, populate_existing=True)
    cursor = db.get(Cursor, row.id, with_for_update=True)
    if cursor is None:
        cursor = Cursor(booking_id=row.id, state="idle", due_at=now, failures=0)
        db.add(cursor)
    cursor.notified_at = now
    if not cursor.lease_until or cursor.lease_until <= now:
        cursor.lease_id = cursor.lease_until = None
        cursor.due_at = now
        queue(db, cursor, now)
    return cursor


def record(factory, raw, signature, config):
    data = authenticate(raw, signature, config)
    scope, now = service.scope(config), utcnow()
    digest = hashlib.sha256(raw).hexdigest()
    reference = booking.reference(data.get("order_id"))
    event_name = data.get("event") or "shipment.snapshot"
    with factory.begin() as db:
        lock = hashlib.sha256((scope + digest).encode()).digest()[:8]
        db.execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": int.from_bytes(lock, "big", signed=True)},
        )
        old = db.scalar(
            select(Intake).where(Intake.scope == scope, Intake.digest == digest)
        )
        if old:
            old.duplicates += 1
            old.last_seen_at = now
            return {"received": True}
        row = (
            db.scalar(
                select(Booking).where(
                    Booking.scope == scope, Booking.provider_id == reference
                )
            )
            if reference
            else None
        )
        state = (
            "ignored" if event_name not in EVENTS else "matched" if row else "unmatched"
        )
        inbox = Intake(
            id=uuid4(),
            scope=scope,
            environment=service.provider_environment(config),
            digest=digest,
            event=event_name,
            provider_id=reference,
            booking_id=row.id if state == "matched" else None,
            state=state,
            duplicates=0,
            received_at=now,
            last_seen_at=now,
        )
        inbox.encrypted_payload = crypto.seal(
            raw.decode("utf8"),
            f"shipping:webhook:v1:{inbox.id}:{scope}:{digest}",
            config,
        )
        db.add(inbox)
        if state == "matched":
            wake(db, row, config, now)
    # No account existence, provider status or party data is disclosed to the caller.
    return {"received": True}


def sweep(factory, config, *, limit=25, now=None):
    if not config.SHIPPING_ENABLED or not config.SHIPPING_TRACKING_ENABLED:
        return 0
    configure(config)
    now = now or utcnow()
    scope = service.scope(config)
    with factory.begin() as db:
        fresh = list(
            db.scalars(
                select(Booking)
                .outerjoin(Cursor, Cursor.booking_id == Booking.id)
                .where(
                    Booking.scope == scope,
                    Booking.provider_id.is_not(None),
                    Cursor.booking_id.is_(None),
                    Booking.created_at
                    >= now - timedelta(seconds=config.SHIPPING_TRACKING_WINDOW_SECONDS),
                )
                .order_by(Booking.created_at)
                .limit(limit)
                .with_for_update(of=Booking, skip_locked=True)
            )
        )
        for row in fresh:
            wake(db, row, config, now)
        rows = list(
            db.scalars(
                select(Cursor)
                .join(Booking)
                .where(
                    Booking.scope == scope,
                    Booking.created_at
                    >= now - timedelta(seconds=config.SHIPPING_TRACKING_WINDOW_SECONDS),
                    Cursor.due_at <= now,
                    or_(Cursor.lease_until.is_(None), Cursor.lease_until <= now),
                )
                .order_by(Cursor.due_at)
                .limit(limit)
                .with_for_update(of=Cursor, skip_locked=True)
            )
        )
        for cursor in rows:
            cursor.lease_id = cursor.lease_until = None
            queue(db, cursor, now)
        late = db.execute(
            select(Intake, Booking)
            .join(
                Booking,
                (Booking.scope == Intake.scope)
                & (Booking.provider_id == Intake.provider_id),
            )
            .where(
                Intake.scope == scope,
                Intake.state == "unmatched",
                Intake.event.in_(EVENTS),
            )
            .order_by(Intake.received_at)
            .limit(limit)
            .with_for_update(of=Intake, skip_locked=True)
        ).all()
        for intake, row in late:
            intake.booking_id, intake.state = row.id, "matched"
            wake(db, row, config, now)
        return len(
            {row.id for row in fresh}
            | {row.booking_id for row in rows}
            | {row.id for _, row in late}
        )


@observed_async("shipping.track")
async def process_event(factory, event_id, *, config=None, adapter=None):
    if config is None:
        from api.v1.utils.config import settings

        config = settings
    if not config.SHIPPING_ENABLED or not config.SHIPPING_TRACKING_ENABLED:
        return "disabled"
    configure(config)
    now, claim = utcnow(), uuid4()
    with factory.begin() as db:
        event = db.get(OutboxEvent, UUID(str(event_id)))
        if not event or event.event_type != EVENT:
            return "irrelevant"
        cursor = db.get(Cursor, UUID(event.refs["booking_id"]), with_for_update=True)
        if not cursor or cursor.event_id != event.id:
            return "superseded"
        row = db.get(Booking, cursor.booking_id)
        if not row or row.scope != service.scope(config):
            return "unavailable"
        if cursor.lease_until and cursor.lease_until > now:
            return "busy"
        if cursor.due_at > now:
            return "deferred"
        cursor.state, cursor.lease_id = "reading", claim
        cursor.lease_until = now + timedelta(
            seconds=config.SHIPPING_TIMEOUT_SECONDS + 30
        )
        ident = row.id
    outcome = "unavailable"
    try:
        from . import cancellation

        await cancellation.process(factory, ident, config, adapter=adapter)
        result = await booking.refresh_system(factory, ident, config, adapter=adapter)
        outcome = result["refresh_outcome"]
    except (HTTPException, ValueError):
        pass
    with factory.begin() as db:
        cursor = db.get(Cursor, ident, with_for_update=True)
        if cursor.lease_id != claim:
            return "superseded"
        finished = utcnow()
        cursor.lease_id = cursor.lease_until = None
        cursor.state, cursor.event_id, cursor.checked_at = "idle", None, finished
        if outcome == "unavailable":
            cursor.failures = min(cursor.failures + 1, 32)
            delay = min(
                config.SHIPPING_TRACKING_INTERVAL_SECONDS,
                30 * 2 ** min(cursor.failures, 6),
            )
        else:
            cursor.failures = 0
            cursor.succeeded_at = finished
            delay = config.SHIPPING_TRACKING_INTERVAL_SECONDS
        cursor.due_at = finished + timedelta(seconds=delay)
        if cursor.notified_at and cursor.notified_at > now:
            cursor.due_at = finished
    return outcome


_UNSUPPLIED = object()


def view(db, row, config, *, cursor=_UNSUPPLIED):
    if not config.SHIPPING_TRACKING_ENABLED:
        return {"state": "disabled", "last_lookup_at": None}
    if cursor is _UNSUPPLIED:
        cursor = db.get(Cursor, row.id)
    if not cursor:
        return {"state": "awaiting_lookup", "last_lookup_at": None}
    now = utcnow()
    state = "current"
    if cursor.lease_until and cursor.lease_until > now:
        state = "checking"
    elif cursor.failures:
        state = "delayed"
    elif cursor.succeeded_at is None:
        state = "awaiting_lookup"
    elif (
        cursor.succeeded_at
        + timedelta(seconds=config.SHIPPING_TRACKING_INTERVAL_SECONDS * 2)
        < now
    ):
        state = "stale"
    elif row.state == "review":
        state = "review"
    return {"state": state, "last_lookup_at": cursor.succeeded_at}

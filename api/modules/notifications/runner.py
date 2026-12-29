"""Commit send reservations/watchdogs before I/O; ambiguous sends never auto-retry."""

import asyncio
from datetime import timedelta
from time import perf_counter
from uuid import UUID, uuid4

from sqlalchemy import select

from api.infrastructure.identity.models import BrowserSession
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.infrastructure.telemetry import observe, span
from api.v1.app.notifications import push
from api.v1.app.notifications.preferences import preferences
from api.v1.utils.config import settings

from . import smtp, web_push
from .events import context, recipient
from .models import EmailDelivery, PushDelivery


def accept_event(db, event):
    # Creation belongs to the source event transaction; this handler is DB-only.
    return None


def recovery(db, row, due, event_type="notifications.email"):
    if row.recovery_id:
        jobs.cancel_deadline(db, row.recovery_id)
    deadline = jobs.schedule(db, event_type, {"delivery_id": row.id}, due)
    db.flush()
    row.recovery_id = deadline.id


async def _process_event(factory, event_id, *, adapter=None, now=None):
    now = now or utcnow()
    with factory.begin() as db:
        event = db.get(OutboxEvent, UUID(str(event_id)))
        if not event or event.event_type not in {
            "notifications.email",
            "notifications.push",
        }:
            return "irrelevant"
        is_push = event.event_type == "notifications.push"
        model = PushDelivery if is_push else EmailDelivery
        channel = "PUSH" if is_push else "EMAIL"
        max_attempts = getattr(settings, f"NOTIFICATION_{channel}_MAX_ATTEMPTS")
        event_type = event.event_type
        row = db.scalar(
            select(model)
            .where(model.id == UUID(event.refs["delivery_id"]))
            .with_for_update()
        )
        if not row:
            return "missing"
        if row.state in {"accepted", "failed", "uncertain", "suppressed"}:
            return row.state
        if row.state == "running":
            if row.lease_until > now:
                return "busy"
            row.state = "uncertain"
            row.updated_at = now
            return row.state
        if row.available_at > now:
            return "scheduled"
        source = db.get(OutboxEvent, row.event_id)
        data = context(db, source, now) if source else None
        user = recipient(db, row.user_id)
        if (
            not data
            or row.user_id not in data[0]
            or not user
            or (
                not is_push
                and (
                    not user.email_verified or not preferences(db, row.user_id)["email"]
                )
            )
        ):
            row.state, row.updated_at = "suppressed", now
            return row.state
        subscription = None
        subscription_updated = None
        if is_push:
            if not web_push.configured():
                row.state, row.updated_at = "suppressed", now
                return row.state
            subscription = (
                db.get(push.PushSubscription, row.subscription_id)
                if row.subscription_id
                else None
            )
            session = (
                db.get(BrowserSession, subscription.session_id)
                if subscription
                else None
            )
            if (
                not subscription
                or subscription.user_id != row.user_id
                or not session
                or session.user_id != row.user_id
                or session.revoked_at
                or session.expires_at <= now
                or session.idle_expires_at <= now
                or subscription.updated_at
                < now - timedelta(days=settings.WEB_PUSH_SUBSCRIPTION_MAX_AGE_DAYS)
            ):
                row.state, row.updated_at = "suppressed", now
                return row.state
            subscription_updated = subscription.updated_at
            try:
                address = push.open_subscription(subscription).model_dump()
            except push.HTTPException:
                row.state, row.updated_at = "failed", now
                return row.state
        else:
            address = user.email
        if row.attempts >= max_attempts:
            row.state, row.updated_at = "failed", now
            return row.state
        token = uuid4()
        row.lease_id = token
        row.lease_until = now + timedelta(
            seconds=getattr(settings, f"NOTIFICATION_{channel}_LEASE_SECONDS")
        )
        row.attempts += 1
        row.state, row.updated_at = "running", now
        recovery(db, row, row.lease_until, event_type)
        ident, title, body = row.id, data[1], data[2]
        target_user_id = row.user_id
        href = data[3].get(row.user_id) if len(data) > 3 and isinstance(data[3], dict) else None
        subscription_id = subscription.id if subscription else None
    try:
        if adapter is not None:
            coro = adapter(address, title, body, ident)
        elif is_push:
            coro = web_push.send(address, title, body, ident)
        else:
            coro = smtp.send(address, title, body, ident, href=href)
        outcome = await asyncio.wait_for(
            coro,
            timeout=settings.IO_TIMEOUT_SECONDS,
        )
    except Exception:  # noqa: BLE001 - preserve unknown external-effect outcome, never exception content
        outcome = "uncertain"
    if outcome not in {"accepted", "retry", "failed", "uncertain", "expired"}:
        outcome = "uncertain"
    with factory.begin() as db:
        row = db.scalar(select(model).where(model.id == ident).with_for_update())
        if not row or row.lease_id != token or row.state != "running":
            return "superseded"
        if row.recovery_id:
            jobs.cancel_deadline(db, row.recovery_id)
        row.recovery_id = None
        row.lease_id, row.lease_until = None, None
        row.updated_at = utcnow()
        if is_push and outcome == "expired":
            db.query(push.PushSubscription).filter(
                push.PushSubscription.id == subscription_id,
                push.PushSubscription.updated_at == subscription_updated,
            ).delete(synchronize_session=False)
            outcome = "suppressed"
        if outcome == "retry" and row.attempts < max_attempts:
            row.state = "queued"
            row.available_at = now + timedelta(
                seconds=min(
                    300,
                    getattr(settings, f"NOTIFICATION_{channel}_RETRY_SECONDS")
                    * 2 ** (row.attempts - 1),
                )
            )
            recovery(db, row, row.available_at, event_type)
        else:
            row.state = "failed" if outcome == "retry" else outcome
        final_state = row.state
    if not is_push and adapter is None and final_state == "accepted":
        try:
            from .mobile_push import send_expo_push

            push_data: dict[str, str] = {}
            if isinstance(href, str) and href:
                if "/seller/orders/" in href:
                    push_data = {
                        "order_id": href.rstrip("/").split("/")[-1],
                        "role": "seller",
                    }
                elif "/orders/" in href:
                    push_data = {
                        "order_id": href.rstrip("/").split("/")[-1],
                        "role": "buyer",
                    }
                elif "/seller/proceeds" in href or "/seller/payouts" in href:
                    push_data = {"screen": "proceeds", "role": "seller"}
            with factory() as push_db:
                send_expo_push(
                    push_db,
                    target_user_id,
                    title=str(title)[:120],
                    body=str(body)[:220],
                    data=push_data,
                )
        except Exception:
            return final_state
    return final_state


async def process_event(factory, event_id, *, adapter=None, now=None):
    started = perf_counter()
    outcome = "error"
    with factory() as db:
        event = db.get(OutboxEvent, UUID(str(event_id)))
        if not event or event.event_type not in {
            "notifications.email",
            "notifications.push",
        }:
            return "irrelevant"
        operation, parent = event.event_type, event.traceparent
    with span(operation, parent=parent):
        try:
            outcome = await _process_event(factory, event_id, adapter=adapter, now=now)
            return outcome
        finally:
            observe(operation, outcome, perf_counter() - started)

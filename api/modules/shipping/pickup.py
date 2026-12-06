"""Canonical carrier collection, never buyer handover or financial release."""

import json
from uuid import uuid5

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce.ledger import digest

from . import booking, crypto, service
from .models import ShippingBooking as Booking
from .models import ShippingBookingRead as Read

COLLECTED = {"picked_up", "in_transit", "completed", "delivered"}
DELIVERED = {"completed", "delivered"}
CANCELLED = {"cancelled", "canceled"}


def status(data):
    value = data.get("status")
    return (
        value.strip().lower().replace("-", "_").replace(" ", "_")
        if isinstance(value, str)
        else ""
    )


def evidence(row, observation, config):
    if (
        row.scope != service.scope(config)
        or observation.booking_id != row.id
        or observation.outcome != "verified"
        or not observation.encrypted_response
    ):
        raise ValueError("Unverified carrier observation")
    data = json.loads(
        crypto.open_text(
            observation.encrypted_response,
            booking.aad(row, "read:" + str(observation.id)),
            config,
        )
    )
    original = (
        json.loads(
            crypto.open_text(
                row.encrypted_response, booking.aad(row, "response"), config
            )
        )
        if row.encrypted_response
        else {}
    )
    request = booking.payload(row, config)
    if not booking.matches(
        data,
        request,
        row.provider_id,
        confirmed_charge=booking.matches(original, request, row.provider_id),
    ):
        raise ValueError("Carrier observation differs from original booking")
    return data


def cancellation_pending(db, order, config):
    """A label needs confirmed cancellation and no prior collection before refund."""
    rows = list(db.scalars(select(Booking).where(Booking.order_id == order.id)))
    if not rows:
        return False
    try:
        service.configure(config)
        for row in rows:
            if row.state != "verified" or row.scope != service.scope(config):
                return True
            observations = list(
                db.scalars(
                    select(Read)
                    .where(Read.booking_id == row.id, Read.outcome == "verified")
                    .order_by(Read.created_at.desc(), Read.id.desc())
                    .limit(101)
                )
            )
            if not observations or len(observations) > 100:
                return True
            latest = (
                json.loads(
                    crypto.open_text(
                        row.encrypted_latest, booking.aad(row, "latest"), config
                    )
                )
                if row.encrypted_latest
                else {}
            )
            if status(latest) not in CANCELLED:
                return True
            for observation in observations:
                data = evidence(row, observation, config)
                if status(data) in COLLECTED:
                    return True
            if not any(evidence(row, obs, config) == latest for obs in observations):
                return True
    except (ValueError, TypeError, KeyError):
        return True
    return False


def reconcile(factory, ident, observation_id, config):
    from api.modules.commerce import fulfilment_scope
    from api.modules.commerce.finance_cases import open_case
    from api.modules.commerce.order_models import CheckoutOrder
    from api.modules.commerce.shipment_models import FulfilmentEvent, OrderFulfilment
    from api.modules.notifications.order_updates import publish

    from . import collection

    with factory.begin() as db:
        stub = db.get(Booking, ident)
        if not stub or not stub.order_id:
            return "standalone"
        order = db.scalar(
            select(CheckoutOrder)
            .where(CheckoutOrder.id == stub.order_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        row = db.scalar(
            select(Booking)
            .where(Booking.id == ident)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        observation = db.get(Read, observation_id)
        if not order or not observation or row.state != "verified" or row.read_claim:
            return "unavailable"
        try:
            data = evidence(row, observation, config)
            latest = json.loads(
                crypto.open_text(
                    row.encrypted_latest, booking.aad(row, "latest"), config
                )
            )
            if data != latest or status(data) not in COLLECTED:
                return "not_collection"
        except (ValueError, TypeError, KeyError):
            return "unverified"
        physical = db.get(OrderFulfilment, order.id)
        if physical and physical.state == "dispatched":
            return "recorded"
        try:
            planned = fulfilment_scope.plan(db, order)
            rows, expected = collection.bound(db, order, planned, config)
            if (
                not physical
                or order.status != "paid"
                or physical.state != "packed"
                or planned["waiting_for_decision"]
                or planned["refund_pending"]
                or not fulfilment_scope.matches(db, order, planned)
            ):
                raise ValueError("Physical collection requires reconciliation")
            if any(not collection.usable(r, config) for r in rows):
                raise ValueError("An existing parcel needs reconciliation")
            if len(rows) != expected:
                return "waiting_for_parcels"
        except (ValueError, TypeError, KeyError, service.HTTPException):
            if physical:
                open_case(
                    db,
                    "settlement",
                    physical.attempt_id,
                    "shipping_collection_reconciliation_required",
                    financial_hold=True,
                )
            return "review"
        request = booking.payload(row, config)
        ident = uuid5(order.id, "courier-collection-observed")
        if db.scalar(
            select(FulfilmentEvent.id).where(
                FulfilmentEvent.order_id == order.id,
                FulfilmentEvent.kind == "dispatched",
            )
        ):
            return "recorded"
        physical.state = "dispatched"
        physical.revision += 1
        facts = {
            "source": "carrier_verified",
            "booking_id": str(row.id),
            "observation_id": str(observation.id),
            "carrier": request["courier_name"],
            "tracking_reference": booking.view(row, config)["tracking_reference"] or "",
            "observed_status": status(data),
        }
        event = FulfilmentEvent(
            order_id=order.id,
            client_id=ident,
            kind="dispatched",
            fingerprint=digest(facts),
            data=facts,
            occurred_at=utcnow(),
        )
        db.add(event)
        db.flush()
        publish(db, event)
        return "recorded"


def reconcile_delivery(factory, ident, observation_id, config):
    """Record delivery evidence and notify the buyer; never acknowledge receipt."""
    from api.modules.commerce import fulfilment_scope
    from api.modules.commerce.order_models import CheckoutOrder
    from api.modules.commerce.shipment_models import (
        FulfilmentControl,
        LifecycleEvent,
        OrderFulfilment,
    )
    from api.modules.notifications.order_updates import publish

    from . import collection

    with factory.begin() as db:
        stub = db.get(Booking, ident)
        if not stub or not stub.order_id:
            return "standalone"
        order = db.scalar(
            select(CheckoutOrder)
            .where(CheckoutOrder.id == stub.order_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        row = db.scalar(
            select(Booking)
            .where(Booking.id == ident)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        observation = db.get(Read, observation_id)
        if not order or not observation or row.state != "verified" or row.read_claim:
            return "unavailable"
        try:
            data = evidence(row, observation, config)
            latest = json.loads(
                crypto.open_text(
                    row.encrypted_latest, booking.aad(row, "latest"), config
                )
            )
            if data != latest or status(data) not in DELIVERED:
                return "not_delivered"
        except (ValueError, TypeError, KeyError):
            return "unverified"
        if db.scalar(
            select(LifecycleEvent.id).where(
                LifecycleEvent.order_id == order.id,
                LifecycleEvent.kind.in_(["carrier_delivered", "handover_verified"]),
            )
        ):
            return "recorded"
        physical = db.get(OrderFulfilment, order.id)
        try:
            planned = fulfilment_scope.plan(db, order)
            rows, expected = collection.bound(db, order, planned, config)
            if (
                not physical
                or order.status != "paid"
                or physical.state != "dispatched"
                or planned["waiting_for_decision"]
                or planned["refund_pending"]
                or not fulfilment_scope.matches(db, order, planned)
            ):
                return "not_ready"
            if len(rows) != expected or any(
                not collection.usable(r, config) for r in rows
            ):
                return "waiting_for_parcels"
            for r in rows:
                r_latest = (
                    json.loads(
                        crypto.open_text(
                            r.encrypted_latest, booking.aad(r, "latest"), config
                        )
                    )
                    if r.encrypted_latest
                    else {}
                )
                if status(r_latest) not in DELIVERED:
                    return "waiting_for_parcels"
        except (ValueError, TypeError, KeyError, service.HTTPException):
            return "review"
        control = db.get(FulfilmentControl, order.id)
        if control is None:
            control = FulfilmentControl(
                order_id=order.id, revision=0, failed_attempts=0
            )
            db.add(control)
        control.revision += 1
        request = booking.payload(row, config)
        facts = {
            "item_ids": list(planned["item_quantities"]),
            "item_quantities": planned["item_quantities"],
            "scope_version": planned["scope_version"],
            "receipt_confirmed": False,
            "funds_released": False,
            "source": "carrier_verified",
            "booking_id": str(row.id),
            "observation_id": str(observation.id),
            "carrier": request["courier_name"],
            "tracking_reference": booking.view(row, config)["tracking_reference"] or "",
            "observed_status": status(data),
        }
        event = LifecycleEvent(
            order_id=order.id,
            client_id=uuid5(order.id, "carrier-delivery-observed"),
            sequence=control.revision,
            kind="carrier_delivered",
            fingerprint=digest(facts),
            data=facts,
            occurred_at=utcnow(),
        )
        db.add(event)
        db.flush()
        publish(db, event)
        return "recorded"

"""Read-only parcel progress and explicit seller-reported courier collection.

Booking acceptance and carrier tracking never establish buyer handover or receipt.
"""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from . import booking, paid_scope, service
from .models import ShippingBooking, ShippingOperation


def bound(db, order, planned, config):
    service.configure(config)
    terms = order.snapshot.get("fulfilment", {}).get("terms", {})
    ident = terms.get("shipping_quote_id")
    root = db.get(ShippingOperation, UUID(ident)) if ident else None
    scope = service.scope(config)
    if (
        not root
        or root.actor_id != order.buyer_id
        or root.store_id != order.store_id
        or root.scope != scope
        or root.state != "complete"
    ):
        raise ValueError("Original delivery plan unavailable")
    from .paid_parcels import saved

    request, response = saved(root, "request", config), saved(root, "response", config)
    raw_parcels = response.get("parcels") or []
    is_ondo_local = bool(
        raw_parcels and raw_parcels[0].get("raw") == {"fallback": "ondo_local"}
    )
    rows = list(
        db.scalars(
            select(ShippingBooking)
            .where(ShippingBooking.order_id == order.id)
            .order_by(ShippingBooking.created_at, ShippingBooking.id)
        )
    )
    from api.v1.app.store.models.store_model import Store

    store = db.get(Store, order.store_id)
    if not store or any(row.actor_id != store.owner_id for row in rows):
        raise ValueError("Parcel owner changed")
    if is_ondo_local:
        if any(
            row.store_id != order.store_id
            or row.scope != scope
            or row.quote_id != root.id
            for row in rows
        ):
            raise ValueError("Parcel scope changed")
        return rows, 1
    expected = {
        ident
        for ident, _ in paid_scope.parcels(
            db, order, request["packing"], response, planned
        )
    }
    if any(
        row.store_id != order.store_id
        or row.scope != scope
        or row.quote_id not in expected
        for row in rows
    ):
        raise ValueError("Parcel scope changed")
    for row in rows:
        op = db.get(ShippingOperation, row.quote_id)
        source = saved(op, "request", config) if op else {}
        if source.get("paid_root") != str(root.id):
            raise ValueError("Parcel is not bound to this paid plan")
        paid_scope.validate_binding(source, planned)
    if len({row.quote_id for row in rows}) != len(rows):
        raise ValueError("Duplicate parcel scope")
    return rows, len(expected)


def parcel_info(db, row, number, config):
    from .paid_parcels import saved
    from .schemas import PackageItem

    public = booking.view(row, config)
    local_info = None
    from . import local_partners

    if local_partners.is_local_dispatch_booking(row):
        try:
            local_info = local_partners.merchant_local_dispatch(db, row, config)
        except Exception:
            local_info = None
    op = db.get(ShippingOperation, row.quote_id)
    source = saved(op, "request", config) if op else {}
    items = source.get("command", {}).get("package_items", [])
    contents = []
    if isinstance(items, list) and len(items) <= 20:
        for value in items:
            item = PackageItem.model_validate(value)
            contents.append(
                {
                    "name": item.name,
                    "quantity": item.quantity,
                    "weight_kg": str(item.unit_weight_kg),
                }
            )
    return {
        "number": number,
        "contents": contents,
        "local_dispatch": local_info,
        **{
            key: value
            for key, value in public.items()
            if key
            in (
                "courier_name",
                "courier_status",
                "tracking_reference",
                "state",
                "waybill_path",
            )
        },
    }


def usable(row, config):
    return row.state in {"submitted", "verified"} and booking.view(row, config)[
        "shipment_status"
    ] not in {"cancelled", "canceled", "failed", "returned"}


def cancelled(db, order, planned, config):
    """Display retained original labels after all quantities are held; no authority."""
    from api.v1.app.store.models.store_model import Store

    from . import pickup

    if planned["item_quantities"] or planned["waiting_for_decision"]:
        return None
    rows = list(
        db.scalars(
            select(ShippingBooking)
            .where(ShippingBooking.order_id == order.id)
            .order_by(ShippingBooking.created_at, ShippingBooking.id)
        )
    )
    if not rows or pickup.cancellation_pending(db, order, config):
        return None
    root_id = (
        order.snapshot.get("fulfilment", {}).get("terms", {}).get("shipping_quote_id")
    )
    root = db.get(ShippingOperation, UUID(root_id)) if root_id else None
    store = db.get(Store, order.store_id)
    if (
        not root
        or root.actor_id != order.buyer_id
        or root.store_id != order.store_id
        or root.scope != service.scope(config)
        or root.state != "complete"
        or not store
    ):
        raise ValueError("Original cancelled delivery plan unavailable")
    from .paid_parcels import saved

    for row in rows:
        op = db.get(ShippingOperation, row.quote_id)
        source = saved(op, "request", config) if op else {}
        if (
            row.actor_id != store.owner_id
            or row.store_id != store.id
            or not op
            or op.scope != root.scope
            or op.store_id != store.id
            or source.get("paid_root") != str(root.id)
            or not source.get("paid_scope")
        ):
            raise ValueError("Original cancelled parcel binding unavailable")
    return {
        "state": "cancelled",
        "required_parcels": len(rows),
        "booked_parcels": len(rows),
        "can_book": False,
        "can_record_collection": False,
        "parcels": [
            parcel_info(db, row, index + 1, config) for index, row in enumerate(rows)
        ],
    }


def project(db, order, planned, config):
    try:
        completed = cancelled(db, order, planned, config)
        if completed:
            return completed
        rows, expected = bound(db, order, planned, config)
        safe = all(usable(row, config) for row in rows)
        complete = bool(expected) and len(rows) == expected and safe
        return {
            "state": "review"
            if not safe
            else "booked"
            if complete
            else "partly_booked"
            if rows
            else "not_booked",
            "required_parcels": expected,
            "booked_parcels": len(rows),
            "can_book": safe and not complete,
            "can_record_collection": complete,
            "parcels": [
                parcel_info(db, row, index + 1, config)
                for index, row in enumerate(rows)
            ],
        }
    except (HTTPException, ValueError, KeyError, TypeError, AttributeError):
        return {
            "state": "review",
            "required_parcels": None,
            "booked_parcels": None,
            "can_book": False,
            "can_record_collection": False,
            "parcels": [],
        }


def confirm(db, order, planned, command, config):
    """Validate collection against all original parcel bindings; no booking write."""
    try:
        rows, expected = bound(db, order, planned, config)
        if (
            not expected
            or len(rows) != expected
            or any(not usable(row, config) for row in rows)
        ):
            raise ValueError("Incomplete courier booking")
        parcels = [booking.view(row, config) for row in rows]
    except (HTTPException, ValueError, KeyError, TypeError, AttributeError):
        service.reject(
            "All current parcels need valid courier bookings before confirming collection"
        )
    couriers = {parcel["courier_name"] for parcel in parcels}
    return command.model_copy(
        update={
            "carrier": next(iter(couriers))[:100]
            if len(couriers) == 1
            else "Multiple couriers",
            "tracking_reference": (parcels[0]["tracking_reference"] or "")
            if len(parcels) == 1
            else "",
        }
    )

"""Repack current paid quantities using only the original confirmed rules."""

from decimal import Decimal
from fractions import Fraction
from uuid import uuid5

from sqlalchemy import select

from api.modules.catalog.precision import converted
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.refund_execution import balance, reserved

from . import packing, service


def floor(value):
    return value.numerator // value.denominator


def delivery_budget(db, order, planned):
    """Never spend cancelled/refunded delivery shares or pending refund funding."""
    cap = 0
    for item in db.scalars(select(LedgerItem).where(LedgerItem.order_id == order.id)):
        remaining = Decimal(planned["item_quantities"].get(str(item.id), "0"))
        if not 0 <= remaining <= item.quantity:
            service.reject("The remaining shipment quantities need review")
        proportional = floor(
            Fraction(item.fulfilment_minor)
            * Fraction(remaining)
            / Fraction(item.quantity)
        )
        unencumbered = max(
            0,
            balance(db, item.id, "fulfilment_pending")
            - reserved(db, item.id, "fulfilment_pending"),
        )
        cap += min(proportional, unencumbered)
    return min(order.snapshot["fulfilment"]["fee_minor"], cap)


def parcels(db, order, frozen, response, planned):
    """Return stable order-scoped parcel identities and genuine physical contents."""
    if not planned["partial"]:
        return [
            (uuid5(order.id, f"parcel:{i}"), p)
            for i, p in enumerate(response["parcels"])
        ]
    items = {
        str(i.line_key): i
        for i in db.scalars(select(LedgerItem).where(LedgerItem.order_id == order.id))
    }
    if set(items) != {line["key"] for line in frozen["lines"]}:
        service.reject("The original packing evidence does not match this paid order")
    rebuilt = []
    for line in frozen["lines"]:
        item = items[line["key"]]
        remaining = Decimal(planned["item_quantities"].get(str(item.id), "0"))
        if remaining == 0:
            continue
        if (
            remaining < 0
            or remaining > item.quantity
            or item.quantity != Decimal(line["quantity"])
        ):
            service.reject("The remaining shipment quantities need review")
        shipping = line.get("shipping")
        if not shipping:
            service.reject(
                "This older quote needs its original packing rules confirmed before a changed-quantity shipment"
            )
        profile = packing.Profile.model_validate(shipping["profile"])
        amount = floor(
            Fraction(line["total_minor"])
            * Fraction(remaining)
            / Fraction(item.quantity)
        )
        physical = packing.split(
            profile,
            converted(remaining, Decimal(shipping["base_units_per_unit"])),
            amount,
            name=shipping["name"],
            description=shipping["description"],
            line_key=line["key"],
        )
        # Transit authority remains the originally quoted service for this selection.
        originals = [
            p
            for p, parcel in zip(response["parcels"], frozen["parcels"], strict=True)
            if parcel["line_key"] == line["key"]
        ]
        if not originals:
            service.reject("Original parcel service evidence is unavailable")
        from .checkout_quotes import hours

        original = max(
            originals, key=lambda p: hours(p["selected"]["delivery_estimate"]) or 0
        )
        for parcel in physical:
            rebuilt.append(
                {
                    "request": {
                        **original["request"],
                        **{
                            k: parcel[k]
                            for k in ("package_items", "dimensions_cm", "category_id")
                        },
                    },
                    "selected": original["selected"],
                    "raw": original["raw"],
                    "selected_index": original["selected_index"],
                }
            )
    if not rebuilt or len(rebuilt) > 100:
        service.reject("There are no supported parcel quantities left to dispatch")
    version = planned["scope_version"]
    return [
        (uuid5(order.id, f"parcel:{version}:{i}"), p) for i, p in enumerate(rebuilt)
    ]


def validate_binding(saved, current):
    version = saved.get("paid_scope")
    if version != current["scope_version"] and (
        version is not None or current["partial"]
    ):
        service.reject(
            "The paid parcel scope changed. Review and repack the current quantities before booking"
        )

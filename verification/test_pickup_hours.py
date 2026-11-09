"""Strict physical pickup boundaries use server time, including already-issued codes."""

# ruff: noqa: F401,F811
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import pickup_hours, shipments
from api.modules.commerce.order_models import CheckoutOrder
from api.v1.app.store.models.store_model import Store
from verification.test_fulfilment_lifecycle import (
    buyer_cart,
    catalog,
    chat,
    funded,
    identity,
    perform,
    prepared,
    ready,
    scenario,
    work,
)

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "time,state",
    [
        ("07:59:59", "closed"),
        ("08:00:00", "open"),
        ("16:59:59", "open"),
        ("17:00:00", "closed"),
    ],
)
def test_server_time_zone_boundaries(time, state):
    at = datetime.fromisoformat("2026-11-09T" + time + "+00:00")
    result = pickup_hours.status({"mon": ["09:00", "18:00"]}, now=at)
    assert result["state"] == state


def test_code_issuance_and_handover_are_denied_when_closed_and_expiry_stops_at_close(
    funded,
):
    from uuid import UUID

    ctx, order, *_ = funded
    base = (utcnow() + timedelta(days=1)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    with ctx[0].begin() as db:
        db.get(Store, ctx[3]).business_hours = {
            d: ["12:00", "12:05"] for d in pickup_hours.DAYS
        }
    ready(funded)
    perform(funded, "notice", now=base - timedelta(minutes=10))
    with pytest.raises(HTTPException) as denied:
        perform(funded, "code", now=base - timedelta(seconds=1))
    assert "opening hours" in denied.value.detail
    issued = perform(funded, "code", now=base + timedelta(minutes=1))
    assert issued["expires_at"] == base + timedelta(minutes=5)
    with pytest.raises(HTTPException):
        perform(
            funded,
            "handover",
            merchant=True,
            code=issued["code"],
            now=base + timedelta(minutes=5),
        )
    with ctx[0]() as db:
        tracked = shipments.view(
            db,
            db.get(CheckoutOrder, UUID(order["id"])),
            now=base + timedelta(minutes=5),
        )
        assert not tracked["handover_verified"] and not tracked["release_clock_started"]
        assert (
            "code" not in tracked["buyer_actions"]
            and "handover" not in tracked["actions"]
        )
    # A denied outside-hours attempt cannot consume an otherwise-valid in-hours command.
    result = perform(
        funded,
        "handover",
        merchant=True,
        code=issued["code"],
        now=base + timedelta(minutes=2),
    )
    assert result["tracking"]["handover_verified"]


def test_missing_current_hours_fail_closed_for_existing_paid_orders(funded):
    ctx, *_ = funded
    ready(funded)
    perform(funded, "notice")
    with ctx[0].begin() as db:
        db.get(Store, ctx[3]).business_hours = {}
    with pytest.raises(HTTPException) as denied:
        perform(funded, "code")
    assert "opening hours" in denied.value.detail


def test_pickup_setup_needs_declared_hours_and_stale_edits_cannot_overwrite_them(chat):
    from api.modules.commerce import fulfilment
    from api.v1.app.user.models.user_model import User
    from verification.test_fulfilment import pickup

    factory, seller, _, store_id, *_ = chat
    with pytest.raises(HTTPException), factory.begin() as db:
        fulfilment.update(
            db,
            db.get(User, seller),
            pickup().model_copy(update={"business_hours": None}),
        )
    with factory.begin() as db:
        fulfilment.update(db, db.get(User, seller), pickup())
    changed = {"mon": ["09:00", "18:00"]}
    with factory.begin() as db:
        db.get(Store, store_id).business_hours = changed
    with pytest.raises(HTTPException) as conflict, factory.begin() as db:
        fulfilment.update(
            db,
            db.get(User, seller),
            pickup().model_copy(update={"expected_revision": 1}),
        )
    assert "hours changed" in conflict.value.detail
    with factory.begin() as db:
        result = fulfilment.update(
            db,
            db.get(User, seller),
            pickup().model_copy(
                update={"expected_revision": 1, "expected_business_hours": changed}
            ),
        )
        assert result["revision"] == 2

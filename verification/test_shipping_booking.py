"""Durable booking ownership, submit fence and canonical recovery."""

# ruff: noqa: F401
import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select
from verification.test_shipping_preparation import (
    shipping,
    catalog,
    identity,
    work,
    API,
    quote_case,
    prepare,
    reset,
)
from api.modules.shipping import booking, schemas
from api.modules.shipping.models import (
    ShippingBooking,
    ShippingBookingRead,
    ShippingOperation,
)
from api.infrastructure.jobs.models import utcnow

pytestmark = pytest.mark.integration


class BookAPI(API):
    creates = 0
    reads = 0
    timeout = False
    fee = 140010

    async def book(self, body):
        self.creates += 1
        if self.timeout:
            raise TimeoutError()
        self.result = dict(
            provider_reference="SB-synthetic",
            courier_name="Synthetic Courier",
            wallet_debit_minor=self.fee,
            currency="NGN",
            origin_address=body["origin_address"],
            destination_address=body["destination_address"],
            status="pending",
        )
        return dict(self.result)

    async def shipment(self, reference):
        self.reads += 1
        assert reference == "SB-synthetic"
        return dict(self.result)


@pytest.fixture
def ready(shipping):
    shipping = (
        shipping[0],
        shipping[1],
        shipping[2].model_copy(update={"SHIPPING_BOOKING_ENABLED": True}),
    )
    api = BookAPI()
    body = quote_case(shipping, api)
    quote = prepare(shipping, "quote", body, api)
    assert quote["booking_available"] and quote["result"]["booking_available"]
    command = schemas.Book(
        client_id=uuid4(),
        acknowledged=True,
        option_id=quote["result"]["options"][0]["option_id"],
        expected_wallet_debit_minor=140010,
    )
    try:
        yield shipping, api, UUID(quote["id"]), command
    finally:
        with shipping[0].begin() as db:
            ids = select(ShippingBooking.id).where(
                ShippingBooking.actor_id == shipping[1]
            )
            from api.modules.shipping.models import (
                ShippingTrackingCursor,
                ShippingWebhookIntake,
            )

            db.execute(
                delete(ShippingWebhookIntake).where(
                    ShippingWebhookIntake.booking_id.in_(ids)
                )
            )
            db.execute(
                delete(ShippingTrackingCursor).where(
                    ShippingTrackingCursor.booking_id.in_(ids)
                )
            )
            db.execute(
                delete(ShippingBookingRead).where(
                    ShippingBookingRead.booking_id.in_(ids)
                )
            )
            db.execute(
                delete(ShippingBooking).where(ShippingBooking.actor_id == shipping[1])
            )


def submit(ready, **changes):
    case, api, quote, command = ready
    reset(case)
    return asyncio.run(
        booking.book(
            case[0],
            changes.get("actor", case[1]),
            quote,
            changes.get("command", command),
            case[2],
            adapter=api,
        )
    )


def test_repeated_booking_returns_original_and_known_reference_recovers(ready):
    case, api, _, command = ready
    first = submit(ready)
    assert first["state"] == "submitted" and api.creates == 1
    assert first["tracking_reference"] is None  # No courier code was assigned.
    assert (
        submit(ready, command=command.model_copy(update={"client_id": uuid4()}))["id"]
        == first["id"]
    )
    reset(case)
    result = asyncio.run(
        booking.refresh(case[0], case[1], UUID(first["id"]), case[2], adapter=api)
    )
    assert result["state"] == "verified" and api.reads == 1
    assert result["tracking_reference"] is None
    with case[0]() as db:
        row = db.get(ShippingBooking, UUID(first["id"]))
        assert "SB-synthetic" not in row.encrypted_response
        assert "SB-synthetic" not in str(result)
    assert submit(ready)["state"] == "verified" and api.creates == 1


@pytest.mark.parametrize("changed_fee", [False, True])
def test_only_courier_tracking_code_is_exposed_for_a_matching_booking(
    ready, changed_fee
):
    case, api, _, _ = ready
    original = api.book
    if changed_fee:
        api.fee = 150000

    async def booked(body):
        result = await original(body)
        result["tracking_reference"] = "WB-synthetic-123"
        api.result = result
        return dict(result)

    api.book = booked
    result = submit(ready)
    assert result["tracking_reference"] == (None if changed_fee else "WB-synthetic-123")
    assert "SB-synthetic" not in str(result)
    assert "provider_reference" not in result and "source" not in result
    if not changed_fee:
        reset(case)
        refreshed = asyncio.run(
            booking.refresh(case[0], case[1], UUID(result["id"]), case[2], adapter=api)
        )
        assert refreshed["state"] == "verified"
        assert refreshed["tracking_reference"] == "WB-synthetic-123"
    assert api.creates == 1


def test_other_merchant_cannot_refresh_or_read_a_booking(ready):
    case, api, _, _ = ready
    result = submit(ready)
    with pytest.raises(HTTPException):
        asyncio.run(
            booking.refresh(case[0], uuid4(), UUID(result["id"]), case[2], adapter=api)
        )
    assert api.reads == 0


@pytest.mark.parametrize(
    "code,expected",
    [
        (None, None),
        ("", None),
        (123, None),
        (" WB-123 ", "WB-123"),
        ("x" * 101, None),
        ("\nWB-123", None),
        ("\x00WB-123", None),
    ],
)
def test_adapter_keeps_booking_id_separate_from_optional_courier_tracking(
    code, expected
):
    from api.infrastructure.shipbubble_adapter import canonical_shipment

    data = canonical_shipment(
        {
            "order_id": "SB-private",
            "courier": {"name": "Courier", "tracking_code": code},
        }
    )
    assert data["provider_reference"] == "SB-private"
    assert data["tracking_reference"] == expected


def test_timeout_never_retries_and_cannot_lookup_an_unknown_reference(ready):
    case, api, _, _ = ready
    api.timeout = True
    first = submit(ready)
    assert first["state"] == "unknown"
    assert submit(ready)["state"] == "unknown" and api.creates == 1
    with pytest.raises(HTTPException):
        asyncio.run(
            booking.refresh(case[0], case[1], UUID(first["id"]), case[2], adapter=api)
        )
    assert api.reads == 0


@pytest.mark.parametrize(
    "change",
    [
        {"acknowledged": False},
        {"expected_wallet_debit_minor": 1},
        {"option_id": uuid4()},
    ],
)
def test_unapproved_or_changed_terms_never_submit(ready, change):
    with pytest.raises(HTTPException):
        submit(ready, command=ready[3].model_copy(update=change))
    assert ready[1].creates == 0


def test_expired_quote_and_nonowner_cannot_book(ready):
    with pytest.raises(HTTPException):
        submit(ready, actor=uuid4())
    case, api, quote, _ = ready
    with case[0].begin() as db:
        row = db.get(ShippingOperation, quote)
        row.created_at = utcnow() - timedelta(hours=2)
        row.expires_at = utcnow() - timedelta(hours=1)
    with pytest.raises(HTTPException):
        submit(ready)
    assert api.creates == 0


def test_wrong_fee_is_saved_for_review_without_rebooking(ready):
    ready[1].fee = 150000
    result = submit(ready)
    assert result["state"] == "review" and result["can_refresh"]
    assert submit(ready)["state"] == "review" and ready[1].creates == 1


def test_mismatched_canonical_address_cannot_verify(ready):
    case, api, _, _ = ready
    result = submit(ready)
    api.result["destination_address"] = "Different address"
    reset(case)
    result = asyncio.run(
        booking.refresh(case[0], case[1], UUID(result["id"]), case[2], adapter=api)
    )
    assert result["state"] == "review" and api.creates == 1


def test_lookup_without_charge_finality_uses_retained_create_but_changed_fee_blocks(
    ready,
):
    case, api, _, _ = ready
    result = submit(ready)
    api.result.update(
        wallet_debit_minor=None,
        booking_fee_minor=140010,
        payment_status=None,
        payment_type=None,
    )
    reset(case)
    result = asyncio.run(
        booking.refresh(case[0], case[1], UUID(result["id"]), case[2], adapter=api)
    )
    assert result["state"] == "verified"
    api.result["booking_fee_minor"] = 1
    reset(case)
    result = asyncio.run(
        booking.refresh(case[0], case[1], UUID(result["id"]), case[2], adapter=api)
    )
    assert result["state"] == "review"


def test_concurrent_commands_share_one_durable_submit_fence(ready):
    case, api, quote, command = ready
    original = api.book

    async def run():
        started, release = asyncio.Event(), asyncio.Event()

        async def paused(body):
            started.set()
            await release.wait()
            return await original(body)

        api.book = paused
        reset(case)
        first = asyncio.create_task(
            booking.book(case[0], case[1], quote, command, case[2], adapter=api)
        )
        await started.wait()
        second = await booking.book(
            case[0],
            case[1],
            quote,
            command.model_copy(update={"client_id": uuid4()}),
            case[2],
            adapter=api,
        )
        assert second["state"] == "submitting"
        release.set()
        result = await first
        assert result["id"] == second["id"]

    asyncio.run(run())
    assert api.creates == 1


def test_provider_result_is_retained_when_access_changes_during_booking(ready):
    case, api, quote, command = ready
    from api.v1.app.store.models.store_model import Store

    original = api.book

    async def changed(body):
        result = await original(body)
        with case[0].begin() as db:
            store = db.scalar(select(Store).where(Store.owner_id == case[1]))
            store.deleted_at = utcnow()
        return result

    api.book = changed
    with pytest.raises(HTTPException):
        submit(ready)
    with case[0]() as db:
        row = db.scalar(
            select(ShippingBooking).where(ShippingBooking.quote_id == quote)
        )
        assert row.state == "submitted" and row.encrypted_response


@pytest.mark.parametrize("envelope", ["list", "results"])
def test_lookup_accepts_actual_and_documented_shapes_without_inventing_debit(envelope):
    import httpx
    from api.infrastructure.shipbubble_adapter import ShipbubblePreparation
    from api.v1.utils.config import settings
    from pydantic import SecretStr

    raw = dict(
        order_id="SB-synthetic",
        courier={"name": "Synthetic Courier", "tracking_code": "WB-synthetic-123"},
        ship_from={"address": "Origin"},
        ship_to={"address": "Destination"},
        payment={"shipping_fee": "75.00", "currency": "NGN"},
        status="pending",
    )

    def handler(request):
        assert request.method == "GET"
        assert request.url.path == "/v1/shipping/labels/list/SB-synthetic"
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": [raw] if envelope == "list" else {"results": [raw]},
            },
        )

    async def run():
        api = ShipbubblePreparation(
            settings.model_copy(
                update={"SHIPBUBBLE_API_KEY": SecretStr("sb_sandbox_synthetic")}
            ),
            transport=httpx.MockTransport(handler),
        )
        try:
            result = await api.shipment("SB-synthetic")
            assert result["tracking_reference"] == "WB-synthetic-123"
            assert result["booking_fee_minor"] == 7500
            assert (
                result["wallet_debit_minor"] is None
            )  # No payment-finality fields in lookup.
        finally:
            await api.close()

    asyncio.run(run())


def test_nonreceipt_lookup_fee_does_not_replace_an_independently_verified_charge(ready):
    case, api, _, _ = ready
    result = submit(ready)
    assert result['state'] == 'submitted'
    api.result.update(wallet_debit_minor=None, booking_fee_minor=16500,
                      financial_receipt=False, payment_type=None, payment_status=None)
    reset(case)
    refreshed = asyncio.run(booking.refresh(case[0],case[1],UUID(result['id']),case[2],adapter=api))
    assert refreshed['state'] == 'verified'
    assert refreshed['wallet_debit_minor'] == 140010  # Original verified receipt.
    assert api.creates == 1


@pytest.mark.parametrize('change', [
    {'currency':'USD'}, {'payment_type':'card'}, {'payment_status':'failed'},
    {'wallet_debit_minor':16500, 'financial_receipt':True},
])
def test_lookup_financial_conflicts_still_require_review(ready, change):
    case, api, _, _ = ready
    result = submit(ready)
    api.result.update(wallet_debit_minor=None,booking_fee_minor=16500,financial_receipt=False)
    api.result.update(change)
    reset(case)
    refreshed = asyncio.run(booking.refresh(case[0],case[1],UUID(result['id']),case[2],adapter=api))
    assert refreshed['state'] == 'review' and api.creates == 1


def test_incomplete_lookup_cannot_certify_an_unverified_creation_charge(ready):
    case, api, _, _ = ready
    api.fee = 100
    result = submit(ready)
    assert result['state'] == 'review'
    api.result.update(wallet_debit_minor=None,booking_fee_minor=16500,financial_receipt=False)
    reset(case)
    refreshed=asyncio.run(booking.refresh(case[0],case[1],UUID(result['id']),case[2],adapter=api))
    assert refreshed['state'] == 'review' and api.creates == 1

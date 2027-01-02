"""Local partner dispatch (Simbi Logistics) multi-parcel flat-rate & lifecycle tests."""

# ruff: noqa: F401, F811
import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import checkout, orders, receipts, shipments
from api.modules.commerce import schemas as cart_schemas
from api.modules.commerce import service as cart_service
from api.modules.commerce.fulfilment import defaults as fulfilment_defaults
from api.modules.commerce.fulfilment_schemas import Address, Choice
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.models import CheckoutReview, FulfilmentSettings
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.shipment_models import (
    FulfilmentEvent,
    LifecycleEvent,
    OrderFulfilment,
)
from api.modules.shipping import (
    checkout_quotes,
    local_partners,
    packing,
    paid_parcels,
    schemas,
    service,
)
from api.modules.shipping.local_dispatch_models import (
    ShippingLocalPartner,
    ShippingRiderLink,
)
from api.modules.shipping.models import (
    ShippingBooking,
    ShippingBookingRead,
    ShippingOperation,
    ShippingTrackingCursor,
    ShippingWebhookIntake,
)
from api.v1.app.enums.enums import StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from verification.test_catalog import catalog, identity, seeded, work
from verification.test_commerce_ledger import begin, evidence, observe
from verification.test_marketplace_cart import buyer_cart, chat
from verification.test_shipping_packing import profile
from verification.test_shipping_preparation import shipping


def test_local_partner_quote_charges_flat_rate_once_across_parcels():
    ident = uuid4()
    origin = {"line": "10 Oba Adesida Road", "city": "Akure", "state": "Ondo"}
    dest = {"line": "24 FUTA South Gate Road", "city": "Akure", "state": "Ondo"}
    partner = ShippingLocalPartner(
        partner_code="simbi_ondo",
        display_name="Simbi Logistics",
        enabled=True,
        routing_mode="primary",
        whatsapp_phone="+2348012345678",
        support_phone="+2348012345678",
        state="Ondo",
        pricing_mode="flat",
        flat_rate_minor=150000,
        zones=[],
        default_eta="Same day – 24 hours",
        updated_at=utcnow(),
    )

    quoted = [
        local_partners.quote_for_route(
            None, origin, dest, ident, idx, partner=partner
        )[1]
        for idx in range(3)
    ]
    assert [q["customer_rate_minor"] for q in quoted] == [150000, 0, 0]
    assert [q["wallet_debit_minor"] for q in quoted] == [150000, 0, 0]
    assert sum(q["customer_rate_minor"] for q in quoted) == 150000

    fallback = [
        checkout_quotes._ondo_fallback_option(ident, idx, within_akure=True)
        for idx in range(3)
    ]
    assert [q["customer_rate_minor"] for q in fallback] == [150000, 0, 0]
    assert [q["wallet_debit_minor"] for q in fallback] == [150000, 0, 0]


@pytest.mark.integration
def test_simbi_local_dispatch_multi_parcel_same_store_charges_single_flat_rate(
    shipping, buyer_cart, monkeypatch
):
    factory, merchant, cfg = shipping
    cfg = cfg.model_copy(
        update={
            "SHIPPING_BOOKING_ENABLED": True,
            "SHIPPING_API_MIN_INTERVAL_SECONDS": 1,
        }
    )
    monkeypatch.setattr("api.v1.utils.config.settings", cfg)
    monkeypatch.setattr(local_partners, "settings", cfg)
    ctx, _ = buyer_cart
    store_id, buyer = ctx[3], ctx[2]

    origin_address = {
        "recipient": "Akure Store",
        "phone": "08030000002",
        "line": "10 Oba Adesida Road, Akure",
        "city": "Akure",
        "state": "Ondo",
        "country": "NG",
    }
    dest_address = {
        "recipient": "Akure Buyer",
        "phone": "08030000001",
        "line": "24 FUTA South Gate Road, Akure",
        "city": "Akure",
        "state": "Ondo",
        "country": "NG",
    }
    flat_rate_minor = 150000

    # Save existing simbi_ondo row state so cleanup restores DB cleanly.
    prior_partner = None
    with factory() as db:
        existing = db.get(ShippingLocalPartner, local_partners.DEFAULT_PARTNER_CODE)
        if existing is not None:
            prior_partner = {
                "display_name": existing.display_name,
                "enabled": existing.enabled,
                "routing_mode": existing.routing_mode,
                "whatsapp_phone": existing.whatsapp_phone,
                "support_phone": existing.support_phone,
                "state": existing.state,
                "pricing_mode": existing.pricing_mode,
                "flat_rate_minor": existing.flat_rate_minor,
                "zones": list(existing.zones or []),
                "default_eta": existing.default_eta,
            }

    p_profile = profile(
        packs=[
            {
                "capacity": "1",
                "tare_weight_kg": "0.05",
                "dimensions_cm": {"length": "20", "width": "15", "height": "10"},
            }
        ]
    )

    # Create 3 distinct products in the same store (yields 3 parcels in packing.plan).
    products = [seeded((factory, merchant, store_id)) for _ in range(3)]

    try:
        with factory.begin() as db:
            partner = db.get(ShippingLocalPartner, local_partners.DEFAULT_PARTNER_CODE)
            if partner is None:
                partner = ShippingLocalPartner(
                    partner_code=local_partners.DEFAULT_PARTNER_CODE,
                    display_name="Simbi Logistics",
                    enabled=True,
                    routing_mode="primary",
                    whatsapp_phone="+2348012345678",
                    support_phone="+2348012345678",
                    state="Ondo",
                    pricing_mode="flat",
                    flat_rate_minor=flat_rate_minor,
                    zones=[],
                    default_eta="Same day – 24 hours",
                    updated_at=utcnow(),
                )
                db.add(partner)
            else:
                partner.display_name = "Simbi Logistics"
                partner.enabled = True
                partner.routing_mode = "primary"
                partner.whatsapp_phone = "+2348012345678"
                partner.support_phone = "+2348012345678"
                partner.state = "Ondo"
                partner.pricing_mode = "flat"
                partner.flat_rate_minor = flat_rate_minor
                partner.zones = []
                partner.default_eta = "Same day – 24 hours"
                partner.updated_at = utcnow()

            db.get(Store, store_id).store_status = StoreStatus.ACTIVE
            terms = fulfilment_defaults()
            terms["delivery"].update(
                enabled=True, coverage="nationwide", dispatch_within_days=1
            )
            db.add(FulfilmentSettings(store_id=store_id, revision=1, config=terms))
            packing.update(
                db,
                db.get(User, merchant),
                packing.Update(
                    expected_revision=0,
                    origin=origin_address,
                    profiles=[p_profile],
                    assignments=[
                        packing.Assignment(variant_id=v_id, profile_id=p_profile.id)
                        for _, v_id, _ in products
                    ],
                ),
            )
            rev = 0
            cart = None
            for p_id, v_id, u_id in products:
                cart = cart_service.put_item(
                    db,
                    buyer,
                    cart_schemas.PutItem(
                        expected_revision=rev,
                        product_id=p_id,
                        variant_id=v_id,
                        unit_id=u_id,
                        quantity="1",
                    ),
                )
                rev = cart["revision"]

        # 1. Request delivery quote (adapter=None exercises live local partner primary routing).
        quote_result = asyncio.run(
            service.checkout_rates(
                factory,
                buyer,
                schemas.CheckoutRates(
                    client_id=uuid4(),
                    store_id=store_id,
                    address=dest_address,
                ),
                cfg,
            )
        )
        assert quote_result["state"] == "complete", quote_result
        public = quote_result["result"]
        assert public["parcel_count"] == 3
        selected = public["selected_option"]
        # Must charge 1x flat rate total (150000), NOT 3x (450000).
        assert selected["customer_rate_minor"] == flat_rate_minor
        assert selected["wallet_debit_minor"] == flat_rate_minor

        # 2. Checkout prepare + order submit.
        store_items = next(
            g["items"] for g in cart["stores"] if g["store_id"] == str(store_id)
        )
        assert len(store_items) == 3
        with factory.begin() as db:
            review = checkout.prepare(
                db,
                buyer,
                cart_schemas.PrepareCheckout(
                    client_id=uuid4(),
                    store_id=store_id,
                    expected_revision=cart["revision"],
                    expected_totals={
                        i["key"]: i["total_minor"] for i in store_items
                    },
                    fulfilment=Choice(
                        method="delivery",
                        expected_settings_revision=1,
                        expected_fee_minor=flat_rate_minor,
                        address=Address(**dest_address),
                        shipping_quote_id=quote_result["id"],
                        shipping_option_id=selected["option_id"],
                    ),
                ),
            )
            order = orders.submit(
                db, buyer, UUID(review["id"]), orders.Submit(client_id=uuid4())
            )
        order_id = UUID(order["id"])
        assert order["snapshot"]["fulfilment"]["fee_minor"] == flat_rate_minor
        assert order["snapshot"]["fulfilment_fee_minor"] == flat_rate_minor

        # 3. Pay order and confirm merchant packing.
        attempt = begin(ctx, order)
        observe(ctx, evidence(ctx, attempt, funded_at=utcnow()), now=utcnow())
        with factory.begin() as db:
            shipments.advance(
                db,
                db.get(User, merchant),
                order_id,
                shipments.Packing(
                    client_id=uuid4(),
                    expected_revision=0,
                    selection_checked=True,
                    packed=True,
                ),
            )

        # 4. Book local dispatch via paid_parcels.ship (idempotent, 1 booking, 1x fee).
        booked = asyncio.run(paid_parcels.ship(factory, merchant, order_id, cfg))
        assert booked["state"] == "verified"
        assert booked["parcel_count"] == 1
        assert booked["wallet_debit_minor"] == flat_rate_minor
        assert booked["local_dispatch"]["partner_code"] == "simbi_ondo"
        rider_url = booked["local_dispatch"]["rider_link"]
        raw_token = rider_url.rsplit("/dispatch/", 1)[1]

        booked_replay = asyncio.run(paid_parcels.ship(factory, merchant, order_id, cfg))
        assert booked_replay["id"] == booked["id"]
        assert booked_replay["wallet_debit_minor"] == flat_rate_minor

        # 5. Rider confirms pickup -> order advances to dispatched and buyer gets 6-digit code.
        with factory.begin() as db:
            link = local_partners.resolve_token(db, raw_token)
            pickup_view = local_partners.record_pickup(
                db,
                link,
                cfg,
                rider_name="Simbi Rider",
                rider_phone="+2348099999999",
            )
            assert pickup_view["status"] == "picked_up"
            fulfilment_row = db.get(OrderFulfilment, order_id)
            assert fulfilment_row.state == "dispatched"
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(FulfilmentEvent)
                    .where(
                        FulfilmentEvent.order_id == order_id,
                        FulfilmentEvent.kind == "dispatched",
                    )
                )
                == 1
            )
            order_row = db.get(CheckoutOrder, order_id)
            buyer_dispatch = local_partners.buyer_local_dispatch(db, order_row, cfg)
            assert buyer_dispatch is not None
            assert buyer_dispatch["rider_status"] == "picked_up"
            delivery_code = buyer_dispatch["delivery_code"]
            assert delivery_code and len(delivery_code) == 6

        # 6. Rider confirms delivery with buyer's 6-digit handover code.
        with factory.begin() as db:
            link = local_partners.resolve_token(db, raw_token)
            delivered_view = local_partners.record_delivery(
                db,
                link,
                cfg,
                handover_code=delivery_code,
                source="rider_link",
            )
            assert delivered_view["status"] == "delivered"
            assert delivered_view["handover_code_verified"] is True

            proof = receipts.receipt_evidence(db, order_id)
            assert proof is not None
            assert proof.kind == "carrier_delivered"
            assert proof.data["funds_released"] is False
            assert len(proof.data["item_quantities"]) == 3

            # 7. Buyer confirms receipt for all 3 items cleanly.
            ledger_items = list(
                db.scalars(
                    select(LedgerItem)
                    .where(LedgerItem.order_id == order_id)
                    .order_by(LedgerItem.id)
                )
            )
            assert len(ledger_items) == 3
            assert sum(i.fulfilment_minor for i in ledger_items) == flat_rate_minor
            confirm_cmd = receipts.Confirm(
                client_id=uuid4(),
                items=[
                    {"item_id": item.id, "quantity": str(item.quantity)}
                    for item in ledger_items
                ],
            )
            receipts.confirm(db, buyer, order_id, confirm_cmd)
            for item in ledger_items:
                assert receipts.remaining(db, item) == 0
            order_row = db.get(CheckoutOrder, order_id)
            assert receipts.summary(db, order_row)["confirmation_available"] is False
    finally:
        with factory.begin() as db:
            ids = select(ShippingBooking.id).where(ShippingBooking.actor_id == merchant)
            db.execute(
                delete(ShippingRiderLink).where(ShippingRiderLink.booking_id.in_(ids))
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
                delete(ShippingBooking).where(ShippingBooking.actor_id == merchant)
            )
            from verification.receipt_cleanup import clear_receipt_work

            clear_receipt_work(db, [buyer])
            db.execute(delete(CheckoutOrder).where(CheckoutOrder.buyer_id == buyer))
            db.execute(delete(CheckoutReview).where(CheckoutReview.buyer_id == buyer))
            db.execute(
                delete(ShippingOperation).where(
                    ShippingOperation.actor_id.in_([buyer, merchant])
                )
            )
            db.execute(
                delete(FulfilmentSettings).where(
                    FulfilmentSettings.store_id == store_id
                )
            )
            partner = db.get(ShippingLocalPartner, local_partners.DEFAULT_PARTNER_CODE)
            if prior_partner is None and partner is not None:
                db.delete(partner)
            elif prior_partner is not None and partner is not None:
                for key, value in prior_partner.items():
                    setattr(partner, key, value)

"""Opt-in actual Shipbubble sandbox acceptance on the isolated verification DB.

This CLI never accepts a live key, funds a provider wallet, or calls Payluk. Local
payment evidence is synthetic, so it is not evidence of a provider-funded sale.
The application shipping services and durable booking fences remain unchanged.
"""

import argparse
import asyncio
import base64
import json
import os
from pathlib import Path
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "var/private/shipbubble/issue6"
PRIVATE = BASE


def private_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as file:
        json.dump(data, file, indent=2, default=str)
    os.chmod(path, 0o600)


def runtime():
    from dotenv import dotenv_values

    from verification.isolation import isolated_environment

    config_path = BASE / "config.json"
    if config_path.exists():
        private = json.loads(config_path.read_text())
    else:
        values = {
            **dotenv_values(ROOT / ".env.compose"),
            **dotenv_values(ROOT / ".env"),
        }
        private = {
            "key": values.get("SHIPBUBBLE_API_KEY")
            or values.get("MP_SHIPBUBBLE_API_KEY")
            or "",
            "encryption": json.dumps({"v1": base64.b64encode(os.urandom(32)).decode()}),
        }
        if not private["key"].startswith("sb_sandbox_"):
            raise ValueError(
                "An actual sandbox credential is required; live execution is forbidden"
            )
        private_write(config_path, private)
    if not private["key"].startswith("sb_sandbox_"):
        raise ValueError("Live execution is forbidden")
    safe = isolated_environment(os.environ)
    safe["DB_NAME"] = "backend_shipbubble_acceptance"
    os.environ.update(safe)
    from pydantic import SecretStr
    from sqlalchemy.orm import sessionmaker

    from api.v1.utils import config as configuration

    cfg = configuration.settings.model_copy(
        update={
            "DB_NAME": safe["DB_NAME"],
            "DB_HOST": safe["DB_HOST"],
            "DB_PORT": int(safe["DB_PORT"]),
            "DB_USER": safe["DB_USER"],
            "DB_PASSWORD": SecretStr(safe["DB_PASSWORD"]),
            "DB_SSLMODE": "disable",
            "SHIPPING_PROVIDER": "shipbubble",
            "SHIPPING_ENABLED": True,
            "SHIPPING_BOOKING_ENABLED": True,
            "SHIPPING_TRACKING_ENABLED": True,
            "SHIPPING_WEBHOOK_ENABLED": True,
            "SHIPPING_ALLOWED_CITIES": [],
            "SHIPPING_ALLOWED_STATES": [],
            "SHIPBUBBLE_API_KEY": SecretStr(private["key"]),
            "SHIPPING_ENCRYPTION_KEYS": SecretStr(private["encryption"]),
            "SHIPPING_API_MIN_INTERVAL_SECONDS": 2,
        }
    )
    configuration.settings = cfg
    from api.v1.database import registry  # noqa: F401
    from api.v1.database.db import create_database_engine

    factory = sessionmaker(bind=create_database_engine(cfg), expire_on_commit=False)
    assert factory.kw["bind"].url.database == "backend_shipbubble_acceptance"
    return factory, cfg


async def prepare(factory, cfg, manifest):
    from api.infrastructure.jobs.models import utcnow
    from api.modules.commerce import checkout, fulfilment, orders, shipments
    from api.modules.commerce import service as cart
    from api.modules.commerce.fulfilment_schemas import Choice
    from api.modules.commerce.models import FulfilmentSettings
    from api.modules.commerce.schemas import PrepareCheckout, PutItem
    from api.modules.shipping import packing, schemas, service
    from api.v1.app.enums.enums import RoleType
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.user.models.user_model import User
    from verification.test_catalog import seeded
    from verification.test_payment_stock_coordination import begin, evidence, observe

    if manifest.get("order_id"):
        return
    if not manifest:
        merchant, buyer, store = uuid4(), uuid4(), uuid4()
        with factory.begin() as db:
            for ident, role, name in [
                (merchant, RoleType.MERCHANT, "Merchant"),
                (buyer, RoleType.BUYER, "Buyer"),
            ]:
                db.add(
                    User(
                        id=ident,
                        first_name="Sandbox",
                        last_name=name,
                        role=role,
                        email=f"martsplaza-shipping-{ident}@example.com",
                        email_verified=True,
                        is_active=True,
                    )
                )
            db.flush()
            db.add(
                Store(
                    id=store,
                    owner_id=merchant,
                    store_name=f"Sandbox parcel acceptance {str(store)[:8]}",
                    location="Akure",
                    address="Akure City Mall, Igbatoro Road, Akure, Ondo, Nigeria",
                    accepting_orders=True,
                )
            )
        product, variant, unit = seeded((factory, merchant, store))
        manifest.update(
            merchant_id=str(merchant),
            buyer_id=str(buyer),
            store_id=str(store),
            product_id=str(product),
            variant_id=str(variant),
            unit_id=str(unit),
            quote_client_id=str(uuid4()),
        )
        private_write(PRIVATE / "session.json", manifest)
    merchant, buyer, store = (
        UUID(manifest[k]) for k in ("merchant_id", "buyer_id", "store_id")
    )
    cats = await service.categories(factory, merchant, cfg)
    category = next((c for c in cats if "food" in c["name"].lower()), None)
    if category is None:
        raise ValueError(
            "No current food category is available; do not guess a category"
        )
    origin = {
        "recipient": "Sandbox Merchant",
        "phone": "08000000001",
        "line": "Akure City Mall, Igbatoro Road",
        "city": "Akure",
        "state": "Ondo",
        "country": "NG",
    }
    destination = {
        **origin,
        "recipient": "Sandbox Buyer",
        "line": "Deji's Palace, Akure",
        "city": "Akure South",
    }
    with factory.begin() as db:
        if db.get(FulfilmentSettings, store) is None:
            terms = fulfilment.defaults()
            terms["delivery"].update(
                enabled=True, coverage="nationwide", dispatch_within_days=1
            )
            db.add(FulfilmentSettings(store_id=store, revision=1, config=terms))
        current = packing.read(db, store)
        if current["revision"] == 0:
            p = packing.Profile(
                id=uuid4(),
                name="Sandbox 500g food pack",
                category_id=category["id"],
                quantity_kind="measure",
                base_unit="kg",
                content_weight_kg_per_base="1",
                packs=[
                    packing.Pack(
                        capacity="0.5",
                        tare_weight_kg="0.05",
                        dimensions_cm={"length": "20", "width": "15", "height": "10"},
                    )
                ],
            )
            packing.update(
                db,
                db.get(User, merchant),
                packing.Update(
                    expected_revision=0,
                    origin=origin,
                    profiles=[p],
                    assignments=[
                        packing.Assignment(
                            variant_id=manifest["variant_id"], profile_id=p.id
                        )
                    ],
                ),
            )
        existing = cart.view(db, buyer)
        if not existing["stores"]:
            cart.put_item(
                db,
                buyer,
                PutItem(
                    expected_revision=existing["revision"],
                    product_id=manifest["product_id"],
                    variant_id=manifest["variant_id"],
                    unit_id=manifest["unit_id"],
                    quantity="1",
                ),
            )
    quote = await service.checkout_rates(
        factory,
        buyer,
        schemas.CheckoutRates(
            client_id=manifest["quote_client_id"], store_id=store, address=destination
        ),
        cfg,
    )
    if quote["state"] != "complete":
        raise ValueError(
            "Actual sandbox quote needs review; its durable request is retained"
        )
    option = quote["result"]["selected_option"]
    with factory.begin() as db:
        current = cart.view(db, buyer)
        review = checkout.prepare(
            db,
            buyer,
            PrepareCheckout(
                client_id=uuid4(),
                store_id=store,
                expected_revision=current["revision"],
                expected_totals={
                    i["key"]: i["total_minor"] for i in current["stores"][0]["items"]
                },
                fulfilment=Choice(
                    method="delivery",
                    expected_settings_revision=fulfilment.view(
                        db, db.get(Store, store)
                    )["revision"],
                    expected_fee_minor=option["customer_rate_minor"],
                    address=destination,
                    shipping_quote_id=quote["id"],
                    shipping_option_id=option["option_id"],
                ),
            ),
        )
        order = orders.submit(
            db, buyer, UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
    manifest.update(
        order_id=order["id"],
        quote_id=quote["id"],
        quoted_parcels=quote["result"]["parcel_count"],
        quoted_fee_minor=option["customer_rate_minor"],
    )
    private_write(PRIVATE / "session.json", manifest)
    ctx = (factory, merchant, buyer, store)
    attempt = begin(ctx, order)
    observe(ctx, evidence(ctx, attempt, funded_at=utcnow()), now=utcnow())
    with factory.begin() as db:
        shipments.advance(
            db,
            db.get(User, merchant),
            UUID(order["id"]),
            shipments.Packing(
                client_id=uuid4(),
                expected_revision=0,
                selection_checked=True,
                packed=True,
            ),
        )
    manifest["local_payment_evidence"] = "synthetic_only"
    private_write(PRIVATE / "session.json", manifest)


def bootstrap(factory, cfg):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    admin = create_engine(
        make_url(cfg.DATABASE_URL).set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    try:
        with admin.connect() as db:
            if not db.scalar(
                text(
                    "SELECT 1 FROM pg_database WHERE datname='backend_shipbubble_acceptance'"
                )
            ):
                db.execute(text("CREATE DATABASE backend_shipbubble_acceptance"))
    finally:
        admin.dispose()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")


def cancel_half(factory, manifest):
    from uuid import uuid5

    from sqlalchemy import select

    from api.modules.commerce import cancellations, fulfilment_scope, shipments
    from api.modules.commerce.ledger_models import LedgerItem
    from api.modules.commerce.order_models import CheckoutOrder
    from api.modules.shipping.models import ShippingBooking
    from api.v1.app.user.models.user_model import User

    with factory.begin() as db:
        order = db.get(CheckoutOrder, UUID(manifest["order_id"]), with_for_update=True)
        if db.scalar(
            select(ShippingBooking.id)
            .where(ShippingBooking.order_id == order.id)
            .limit(1)
        ):
            raise ValueError(
                "Do not change a scenario after labels have been submitted"
            )
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id == order.id))
        cancellations.request(
            db,
            order.buyer_id,
            order.id,
            cancellations.Request(
                client_id=uuid5(order.id, "sandbox-partial-cancellation"),
                mode="cancel_now",
                reason="Sandbox partial-quantity packing acceptance",
                items=[{"item_id": item.id, "quantity": "0.5"}],
            ),
        )
        scope = fulfilment_scope.plan(db, order)
        tracked = shipments.view(db, order)
        if tracked["packing_scope_changed"]:
            shipments.advance(
                db,
                db.get(User, UUID(manifest["merchant_id"])),
                order.id,
                shipments.Packing(
                    client_id=uuid5(order.id, "sandbox-partial-repacking"),
                    expected_revision=tracked["revision"],
                    expected_scope_version=scope["scope_version"],
                    selection_checked=True,
                    packed=True,
                ),
            )
    manifest["partial_cancellation_repacked"] = True
    private_write(PRIVATE / "session.json", manifest)


async def simulate_webhook(api, reference):
    # The documented simulator acknowledges without a data envelope; do not
    # change the business transport's required data contracts for this test tool.
    async with api.client.stream(
        "POST",
        f"shipping/labels/webhooks/{reference}",
        json={"status_code": "in_transit"},
    ) as response:
        raw = bytearray()
        async for chunk in response.aiter_bytes():
            if len(raw) + len(chunk) > 524288:
                raise ValueError("Simulator response too large")
            raw.extend(chunk)
        payload = json.loads(raw)
        if response.status_code != 200 or payload.get("status") != "success":
            raise ValueError("The provider did not acknowledge the webhook simulation")
        return {"provider_acknowledged": True, "message": payload.get("message")}


async def paced(operation, cfg):
    """Wait only for pre-I/O budget denials; never retry an HTTP provider write."""
    from fastapi import HTTPException

    for attempt in range(4):
        try:
            return await operation()
        except HTTPException as exc:
            if exc.status_code != 429 or attempt == 3:
                raise
            await asyncio.sleep(cfg.SHIPPING_API_MIN_INTERVAL_SECONDS + 0.1)


async def cancel_scheduled(factory, cfg, manifest):
    from uuid import uuid5

    from sqlalchemy import select

    from api.modules.commerce import cancellations
    from api.modules.commerce.ledger_models import LedgerItem
    from api.modules.commerce.order_models import CheckoutOrder
    from api.modules.shipping import booking, cancellation, service
    from api.modules.shipping.models import ShippingBooking

    # This harness's runtime accepts sandbox keys only and a separate local DB.
    # All writes below use unchanged application authorization and durable fences.
    with factory.begin() as db:
        order = db.get(CheckoutOrder, UUID(manifest["order_id"]))
        items = list(
            db.scalars(select(LedgerItem).where(LedgerItem.order_id == order.id))
        )
        ids = list(
            db.scalars(
                select(ShippingBooking.id)
                .where(ShippingBooking.order_id == order.id)
                .order_by(ShippingBooking.created_at)
            )
        )
        if not ids:
            raise ValueError("Book the retained sandbox scenario before cancellation")
        cancellations.request(
            db,
            order.buyer_id,
            order.id,
            cancellations.Request(
                client_id=uuid5(order.id, "sandbox-full-courier-cancellation"),
                mode="cancel_now",
                reason="Sandbox scheduled shipment cancellation acceptance",
                items=[
                    {"item_id": item.id, "quantity": str(item.quantity)}
                    for item in items
                ],
            ),
        )
    manifest["full_cancellation_requested"] = True
    private_write(PRIVATE / "session.json", manifest)
    api = service.adapter_for(cfg)

    class Counted:
        async def cancel(self, reference):
            manifest["cancel_write_attempts"] = (
                manifest.get("cancel_write_attempts", 0) + 1
            )
            private_write(PRIVATE / "session.json", manifest)
            await api.cancel(reference)

    try:
        for ident in ids:
            await paced(lambda: booking.refresh_system(factory, ident, cfg), cfg)
            await paced(
                lambda: cancellation.process(factory, ident, cfg, adapter=Counted()),
                cfg,
            )
            await paced(lambda: booking.refresh_system(factory, ident, cfg), cfg)
            await paced(
                lambda: cancellation.process(factory, ident, cfg, adapter=Counted()),
                cfg,
            )
    finally:
        await api.close()


def report(factory, cfg, manifest):
    from sqlalchemy import func, select

    from api.modules.commerce.order_models import CheckoutOrder
    from api.modules.shipping import booking, collection, documents, pickup, service
    from api.modules.shipping.models import (
        ShippingBooking,
        ShippingCancellation,
        ShippingWebhookIntake,
    )

    order = UUID(manifest["order_id"]) if manifest.get("order_id") else None
    with factory() as db:
        bookings = (
            list(
                db.scalars(
                    select(ShippingBooking).where(ShippingBooking.order_id == order)
                )
            )
            if order
            else []
        )
        callbacks = dict(
            db.execute(
                select(ShippingWebhookIntake.state, func.count())
                .where(ShippingWebhookIntake.scope == service.scope(cfg))
                .group_by(ShippingWebhookIntake.state)
            ).all()
        )
        from api.modules.commerce import fulfilment_scope, shipments

        owned_order = db.get(CheckoutOrder, order) if order else None
        progress = (
            collection.project(
                db, owned_order, fulfilment_scope.plan(db, owned_order), cfg
            )
            if owned_order
            else None
        )
        tracking = shipments.view(db, owned_order) if owned_order else None
        return {
            "application_projection": {
                "courier_state": progress["state"],
                "visible_parcels": len(progress["parcels"]),
                "can_book": progress["can_book"],
                "can_record_collection": progress["can_record_collection"],
                "handover_verified": tracking["handover_verified"],
            }
            if progress and tracking
            else None,
            "environment": "actual_shipbubble_sandbox",
            "local_payment_evidence": manifest.get(
                "local_payment_evidence", "not_created"
            ),
            "quoted_parcels": manifest.get("quoted_parcels"),
            "partial_cancellation_repacked": manifest.get(
                "partial_cancellation_repacked", False
            ),
            "webhook_simulator_acknowledgements": manifest.get(
                "webhook_simulator_acknowledgements", []
            ),
            "quoted_fee_minor": manifest.get("quoted_fee_minor"),
            "cancel_write_attempts": manifest.get("cancel_write_attempts", 0),
            "courier_refund_hold": pickup.cancellation_pending(
                db, db.get(CheckoutOrder, order), cfg
            )
            if manifest.get("full_cancellation_requested") and order
            else None,
            "cancellation_states": [
                r.state
                for r in db.scalars(
                    select(ShippingCancellation).where(
                        ShippingCancellation.order_id == order
                    )
                )
            ]
            if order
            else [],
            "bookings": [
                {
                    "state": b.state,
                    "shipment_status": booking.view(b, cfg)["shipment_status"],
                    "waybill_available": documents.waybill(b, cfg) is not None,
                    "manifest_packages": sum(
                        x["quantity"]
                        for x in collection.parcel_info(db, b, 1, cfg)["contents"]
                    ),
                    "fee_minor": booking.payload(b, cfg)["wallet_debit_minor"],
                }
                for b in bookings
            ],
            "callbacks": callbacks,
            "live_serviceability_verified": False,
            "real_money_moved": False,
        }


async def execute(action):
    from sqlalchemy import select

    factory, cfg = runtime()
    path = PRIVATE / "session.json"
    manifest = json.loads(path.read_text()) if path.exists() else {}
    if action == "init":
        bootstrap(factory, cfg)
        return {"dedicated_acceptance_database_ready": True}
    if action == "prepare":
        await prepare(factory, cfg, manifest)
    elif action == "cancel":
        await cancel_scheduled(factory, cfg, manifest)
    elif action == "partial":
        cancel_half(factory, manifest)
    elif action == "book":
        from api.modules.shipping import booking

        await booking.auto_ship_order(
            factory, UUID(manifest["merchant_id"]), UUID(manifest["order_id"]), cfg
        )
    elif action in {"refresh", "simulate", "callbacks"}:
        from api.modules.shipping import booking, service, tracking
        from api.modules.shipping.models import ShippingBooking, ShippingTrackingCursor

        with factory() as db:
            rows = list(
                db.scalars(
                    select(ShippingBooking).where(
                        ShippingBooking.order_id == UUID(manifest["order_id"])
                    )
                )
            )
            ids = [(r.id, r.provider_id) for r in rows]
        for ident, reference in ids:
            if action == "refresh" and reference:
                from fastapi import HTTPException

                for attempt in range(4):
                    try:
                        await booking.refresh(
                            factory, UUID(manifest["merchant_id"]), ident, cfg
                        )
                        break
                    except HTTPException as exc:
                        if exc.status_code != 429 or attempt == 3:
                            raise
                        await asyncio.sleep(cfg.SHIPPING_API_MIN_INTERVAL_SECONDS + 0.1)
            elif action == "simulate" and reference:
                api = service.adapter_for(cfg)
                try:
                    acknowledgement = await service_call(
                        factory,
                        cfg,
                        lambda api=api, reference=reference: simulate_webhook(
                            api, reference
                        ),
                    )
                    manifest.setdefault(
                        "webhook_simulator_acknowledgements", []
                    ).append(acknowledgement)
                    private_write(PRIVATE / "session.json", manifest)
                finally:
                    await api.close()
            elif action == "callbacks":
                with factory() as db:
                    cursor = db.get(ShippingTrackingCursor, ident)
                    event = cursor.event_id if cursor else None
                if event:
                    await tracking.process_event(factory, event, config=cfg)
    result = report(factory, cfg, manifest)
    private_write(PRIVATE / "report.json", result)
    return result


async def service_call(factory, cfg, fn):
    from api.modules.shipping.checkout_quotes import call

    return await call(factory, cfg, fn)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "init",
            "prepare",
            "partial",
            "cancel",
            "book",
            "refresh",
            "simulate",
            "callbacks",
            "report",
        ],
    )
    parser.add_argument(
        "--run",
        default="main",
        help="Separate retained sandbox scenario; never resets booking fences",
    )
    args = parser.parse_args()
    import re

    if not re.fullmatch(r"[a-z0-9-]{1,40}", args.run):
        parser.error("Use a short lowercase run name")
    global PRIVATE
    PRIVATE = BASE if args.run == "main" else BASE / args.run
    action = args.action
    try:
        print(json.dumps(asyncio.run(execute(action)), indent=2))
    except Exception as exc:  # noqa: BLE001 -- diagnostic output must not expose provider payloads
        # Never log provider bodies, secrets, contacts or private references.
        from fastapi import HTTPException

        detail = (
            exc.detail
            if isinstance(exc, HTTPException)
            else "Acceptance step stopped; inspect retained private state before retrying"
        )
        print(
            json.dumps(
                {
                    "result": "needs_review",
                    "detail": detail,
                    "error_type": type(exc).__name__,
                    "constraint": getattr(
                        getattr(getattr(exc, "orig", None), "diag", None),
                        "constraint_name",
                        None,
                    ),
                }
            )
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()

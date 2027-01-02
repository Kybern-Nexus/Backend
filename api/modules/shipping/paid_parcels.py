"""Bridge a paid buyer quote to durable merchant-owned parcel booking fences."""

import hashlib
import json
from datetime import timedelta
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce.order_models import CheckoutOrder

from . import booking, crypto, local_partners, paid_scope, schemas, service
from .checkout_quotes import address_matches, address_payload, call, select_paid_rates
from .models import ShippingBooking as Booking
from .models import ShippingOperation as Operation


def saved(row, phase, config):
    return json.loads(
        crypto.open_text(
            getattr(row, "encrypted_" + phase), service.aad(row, phase), config
        )
    )


def internal_review(factory, order_id, reason):
    from api.modules.commerce.finance_cases import open_case
    from api.modules.commerce.payment_models import PaymentAttempt

    with factory.begin() as db:
        attempt = db.scalar(
            select(PaymentAttempt)
            .where(PaymentAttempt.order_id == order_id)
            .order_by(PaymentAttempt.created_at.desc())
            .limit(1)
        )
        if attempt:
            open_case(db, "settlement", attempt.id, reason, financial_hold=True)
    service.reject(
        "MartsPlaza is reviewing the courier booking. The buyer’s paid delivery fee will not change"
    )


def preflight(db, order, *, command=None):
    from api.modules.commerce import fulfilment_scope, shipments

    if not shipments.paid_scope(db, order):
        service.reject(
            "Verified paid stock and financial allocations are required before courier booking"
        )
    tracked = shipments.view(db, order)
    planned = fulfilment_scope.plan(db, order)
    if command is not None and (
        tracked["revision"] != command.expected_revision
        or (
            command.expected_scope_version is not None
            and str(command.expected_scope_version) != planned["scope_version"]
        )
    ):
        service.reject("Fulfilment changed. Refresh before booking a courier")
    if (
        tracked["state"] != "packed"
        or "dispatch" not in tracked["actions"]
        or not fulfilment_scope.matches(db, order, planned)
    ):
        service.reject(
            "Review the order and confirm its current packing before booking a courier"
        )
    return planned


async def prepare(factory, actor, order_id, config, *, adapter=None):
    booking.configure(config)
    with factory() as db:
        _, store = service.owner(db, actor)
        order = db.get(CheckoutOrder, order_id)
        fulfilment = order.snapshot.get("fulfilment", {}) if order else {}
        terms = fulfilment.get("terms", {})
        if (
            not order
            or order.store_id != store.id
            or order.status != "paid"
            or fulfilment.get("method") != "delivery"
        ):
            service.reject("Paid delivery order unavailable", 409)
        planned = preflight(db, order)
        root_id = terms.get("shipping_quote_id")
        root = db.get(Operation, UUID(root_id)) if root_id else None
        if (
            not root
            or root.actor_id != order.buyer_id
            or root.store_id != order.store_id
            or root.scope != service.scope(config)
            or root.state != "complete"
        ):
            service.reject(
                "This order needs MartsPlaza to review its original delivery quote"
            )
        request, response = (
            saved(root, "request", config),
            saved(root, "response", config),
        )
        if "packing" not in request or not response.get("parcels"):
            service.reject(
                "This order predates confirmed packing details and needs MartsPlaza review"
            )
        frozen = request["packing"]
        paid = fulfilment["fee_minor"]
        if paid != response["public"]["selected_option"]["customer_rate_minor"]:
            service.reject("Paid delivery evidence needs internal review")
        origin, destination = response["origin"], response["destination"]
        origin_email = db.get(service.User, actor).email
        dest_email = db.get(service.User, order.buyer_id).email
        known = {
            row.quote_id: row
            for row in db.scalars(select(Booking).where(Booking.order_id == order.id))
        }
        expected = paid_scope.parcels(db, order, frozen, response, planned)
        expected_ids = {ident for ident, _ in expected}
        if set(known) - expected_ids:
            internal_review(factory, order_id, "shipping_booked_scope_change")
        existing = {ident: db.get(Operation, ident) for ident, _ in expected}
        if any(b.state not in {"submitted", "verified"} for b in known.values()):
            service.reject(
                "An existing parcel booking needs confirmation. Do not book it again"
            )
        if len(known) == len(expected):
            return [
                (
                    ident,
                    known[ident].option_id,
                    booking.payload(known[ident], config)["wallet_debit_minor"],
                )
                for ident, _ in expected
            ]
        paid = paid_scope.delivery_budget(db, order, planned)
        commands = []
        spent = sum(
            booking.payload(b, config)["wallet_debit_minor"] for b in known.values()
        )
        expiry = root.expires_at
        if any(op and op.expires_at > utcnow() for op in existing.values()):
            expiry = max(op.expires_at for op in existing.values() if op)
        refresh = planned["partial"] or root.expires_at <= utcnow()
        for i, (ident, parcel) in enumerate(expected):
            op = existing[ident]
            if ident in known:
                commands.append(
                    (
                        ident,
                        known[ident].option_id,
                        booking.payload(known[ident], config)["wallet_debit_minor"],
                    )
                )
                continue
            if op and op.expires_at > utcnow():
                cached = saved(op, "response", config)
                selected = cached["public"]["options"][0]
                parcel = {
                    **parcel,
                    "raw": cached["raw"],
                    "selected": selected,
                    "selected_index": 0,
                }
            else:
                refresh = refresh or op is not None
            commands.append((ident, parcel, i))
    api = adapter or service.adapter_for(config)
    try:
        if refresh:
            from .checkout_quotes import validate_address_resilient

            origin = await validate_address_resilient(
                factory, config, api, frozen["origin"], origin_email
            )
            destination = await validate_address_resilient(
                factory, config, api, request["command"]["address"], dest_email
            )
            for raw, submitted in (
                (origin, frozen["origin"]),
                (destination, request["command"]["address"]),
            ):
                if not address_matches(raw, submitted, config):
                    internal_review(factory, order_id, "shipping_paid_address_review")
            expiry = utcnow() + timedelta(seconds=config.SHIPPING_QUOTE_TTL_SECONDS)
        prepared = []
        for ident, parcel, index in commands:
            if not isinstance(parcel, dict):
                prepared.append((ident, parcel, index))
                continue
            if refresh:
                rate_request = {
                    **parcel["request"],
                    "origin_reference": origin["provider_reference"],
                    "destination_reference": destination["provider_reference"],
                    "pickup_date": (
                        utcnow().astimezone(ZoneInfo(config.SHIPPING_TIMEZONE)).date()
                        + timedelta(days=1)
                    ).isoformat(),
                }
                raw = await call(
                    factory,
                    config,
                    lambda rate_request=rate_request: api.rates(rate_request),
                )
                public, _ = service.normalize_rates(raw, ident, "pickup")
                if not public["options"]:
                    internal_review(
                        factory, order_id, "shipping_paid_service_unavailable"
                    )
                from .checkout_quotes import hours

                original_hours = hours(
                    expected[index][1]["selected"]["delivery_estimate"]
                )
                eligible = [
                    o
                    for o in public["options"]
                    if original_hours is None
                    or (
                        hours(o["delivery_estimate"]) is not None
                        and hours(o["delivery_estimate"]) <= original_hours
                    )
                ]
                if not eligible:
                    internal_review(factory, order_id, "shipping_paid_transit_review")
                parcel = {
                    **parcel,
                    "request": rate_request,
                    "raw": raw,
                    "_eligible": eligible,
                    "_normalized": public["options"],
                }
            prepared.append((ident, parcel, index))
        unbooked = [parcel for _, parcel, _ in prepared if isinstance(parcel, dict)]
        selections = select_paid_rates(
            [p.get("_eligible", [p["selected"]]) for p in unbooked],
            paid - spent,
            config,
        )
        if selections is None:
            internal_review(factory, order_id, "shipping_paid_cost_increase")
        for parcel, selected in zip(unbooked, selections, strict=True):
            parcel["selected"] = selected
            if "_normalized" in parcel:
                parcel["selected_index"] = next(
                    i
                    for i, o in enumerate(parcel["_normalized"])
                    if o["option_id"] == selected["option_id"]
                )
            spent += selected["wallet_debit_minor"]
        with factory.begin() as db:
            order = db.get(
                CheckoutOrder, order_id, with_for_update=True, populate_existing=True
            )
            if order.status != "paid":
                service.reject("Order is no longer available for booking")
            current = preflight(db, order)
            if current["scope_version"] != planned["scope_version"]:
                service.reject(
                    "Packing changed while checking delivery. Review the current quantities"
                )
            if spent > paid_scope.delivery_budget(db, order, current):
                service.reject(
                    "The remaining paid delivery budget changed. MartsPlaza must review this booking"
                )
            address_ids = []
            for purpose, address, raw in [
                ("origin", frozen["origin"], origin),
                ("destination", request["command"]["address"], destination),
            ]:
                ident = uuid5(order.id, "shipping:" + purpose)
                body = schemas.Address(
                    client_id=ident,
                    acknowledged=True,
                    purpose=purpose,
                    label=address["recipient"][:80],
                    line=address["line"],
                    city=address["city"],
                    state=address["state"],
                    country="NG",
                    phone=address["phone"],
                )
                op = db.get(Operation, ident)
                if op is None:
                    op = Operation(
                        id=ident,
                        actor_id=actor,
                        store_id=order.store_id,
                        client_id=ident,
                        kind="address",
                        environment=service.provider_environment(config),
                        scope=service.scope(config),
                        digest=hashlib.sha256(
                            service.encoded(body.model_dump(mode="json")).encode()
                        ).hexdigest(),
                        created_at=utcnow(),
                    )
                    db.add(op)
                op.state, op.expires_at = "complete", expiry
                op.encrypted_request = crypto.seal(
                    service.encoded({"command": body.model_dump(mode="json")}),
                    service.aad(op, "request"),
                    config,
                )
                op.encrypted_response = crypto.seal(
                    service.encoded(
                        {
                            "raw": raw,
                            "public": service.normalize_address(raw, body, config),
                        }
                    ),
                    service.aad(op, "response"),
                    config,
                )
                address_ids.append(ident)
            db.flush()
            result = []
            for ident, parcel, index in prepared:
                if not isinstance(parcel, dict):
                    result.append((ident, parcel, index))
                    continue
                # Order lock serializes bridge creation; an existing booking always wins.
                old = db.scalar(select(Booking).where(Booking.quote_id == ident))
                if old:
                    result.append(
                        (
                            ident,
                            old.option_id,
                            booking.payload(old, config)["wallet_debit_minor"],
                        )
                    )
                    continue
                body = schemas.Quote(
                    client_id=ident,
                    acknowledged=True,
                    origin_id=address_ids[0],
                    destination_id=address_ids[1],
                    pickup_date=parcel["request"]["pickup_date"],
                    **{
                        k: parcel["request"][k]
                        for k in (
                            "category_id",
                            "package_items",
                            "dimensions_cm",
                            "service_type",
                        )
                    },
                )
                op = db.get(Operation, ident)
                if op is None:
                    op = Operation(
                        id=ident,
                        actor_id=actor,
                        store_id=order.store_id,
                        client_id=ident,
                        kind="quote",
                        environment=service.provider_environment(config),
                        scope=service.scope(config),
                        digest=hashlib.sha256(
                            service.encoded(
                                {
                                    "order": str(order.id),
                                    "parcel": index,
                                    "paid_scope": planned["scope_version"],
                                }
                            ).encode()
                        ).hexdigest(),
                        created_at=utcnow(),
                    )
                    db.add(op)
                selected = parcel["selected"]
                raw = {
                    **parcel["raw"],
                    "options": [parcel["raw"]["options"][parcel["selected_index"]]],
                }
                op.state, op.expires_at = "complete", expiry
                op.encrypted_request = crypto.seal(
                    service.encoded(
                        {
                            "command": body.model_dump(mode="json"),
                            "paid_root": str(root.id),
                            "paid_scope": planned["scope_version"],
                        }
                    ),
                    service.aad(op, "request"),
                    config,
                )
                op.encrypted_response = crypto.seal(
                    service.encoded({"raw": raw, "public": {"options": [selected]}}),
                    service.aad(op, "response"),
                    config,
                )
                result.append(
                    (ident, UUID(selected["option_id"]), selected["wallet_debit_minor"])
                )
            db.flush()
            return result
    finally:
        if adapter is None:
            await api.close()


def selected_partner_code(parcels):
    selected = (parcels[0].get("selected") or {}) if parcels else {}
    return selected.get("partner_code") or local_partners.DEFAULT_PARTNER_CODE


def _book_ondo_local(factory, actor, order_id, config):
    """Create/return a verified local-dispatch booking for Ondo fallback quotes."""
    with factory.begin() as db:
        _, store = service.owner(db, actor)
        order = db.get(CheckoutOrder, order_id)
        fulfilment = order.snapshot.get("fulfilment", {}) if order else {}
        terms = fulfilment.get("terms", {})
        if (
            not order
            or order.store_id != store.id
            or order.status != "paid"
            or fulfilment.get("method") != "delivery"
        ):
            return None
        root_id = terms.get("shipping_quote_id")
        root = db.get(Operation, UUID(root_id)) if root_id else None
        if not root or root.state != "complete" or not root.encrypted_response:
            return None
        response = saved(root, "response", config)
        parcels = response.get("parcels") or []
        if not parcels or parcels[0].get("raw") != {"fallback": "ondo_local"}:
            return None

        preflight(db, order)
        existing = db.scalar(
            select(Booking).where(Booking.quote_id == root.id)
        )
        if existing:
            local_partners.mint_rider_link(
                db, existing, order, selected_partner_code(parcels), config
            )
            v = booking.view(existing, config)
            return {
                **v,
                "parcels": [v],
                "parcel_count": 1,
                "wallet_debit_minor": v["wallet_debit_minor"],
                "local_dispatch": local_partners.merchant_local_dispatch(
                    db, existing, config
                ),
            }

        selected = parcels[0]["selected"]
        fee_minor = int(selected.get("wallet_debit_minor") or fulfilment.get("fee_minor") or 150000)
        option_id = UUID(str(selected["option_id"]))
        bid = uuid5(order.id, f"ondo-booking:{root.id}")
        cid = uuid5(order.id, f"ondo-client:{root.id}")
        scope_val = service.scope(config)
        now = utcnow()
        req_payload = {
            "courier_name": selected.get("courier_name", "Ondo Local Dispatch"),
            "partner_code": selected.get("partner_code"),
            "wallet_debit_minor": fee_minor,
            "service_type": "pickup",
            "fallback": "ondo_local",
        }
        digest = hashlib.sha256(service.encoded(req_payload).encode()).hexdigest()
        tracking_ref = f"ONDO-{order.reference}"
        res_payload = {
            "status": "confirmed",
            "tracking_reference": tracking_ref,
            "courier_name": req_payload["courier_name"],
            "source": {"courier_name": req_payload["courier_name"]},
        }
        row = Booking(
            id=bid,
            environment=service.provider_environment(config),
            quote_id=root.id,
            actor_id=actor,
            store_id=store.id,
            order_id=order.id,
            client_id=cid,
            option_id=option_id,
            scope=scope_val,
            digest=digest,
            state="verified",
            provider_id=tracking_ref,
            encrypted_request="",
            created_at=now,
            checked_at=now,
        )
        row.encrypted_request = crypto.seal(
            service.encoded(req_payload), booking.aad(row, "request"), config
        )
        row.encrypted_response = crypto.seal(
            service.encoded(res_payload), booking.aad(row, "response"), config
        )
        db.add(row)
        db.flush()
        local_partners.mint_rider_link(
            db, row, order, selected_partner_code(parcels), config
        )
        v = booking.view(row, config)
        return {
            **v,
            "parcels": [v],
            "parcel_count": 1,
            "wallet_debit_minor": v["wallet_debit_minor"],
            "local_dispatch": local_partners.merchant_local_dispatch(db, row, config),
        }


async def ship(factory, actor, order_id, config, *, adapter=None):
    if adapter is None:
        local_result = _book_ondo_local(factory, actor, order_id, config)
        if local_result is not None:
            return local_result
    commands = await prepare(factory, actor, order_id, config, adapter=adapter)
    results = []
    for ident, option, fee in commands:

        async def submit(ident=ident, option=option, fee=fee):
            return await booking.book(
                factory,
                actor,
                ident,
                schemas.Book(
                    client_id=uuid5(order_id, "book:" + str(ident)),
                    acknowledged=True,
                    option_id=option,
                    expected_wallet_debit_minor=fee,
                    order_id=order_id,
                ),
                config,
                adapter=adapter,
            )

        for attempt in range(4):
            try:
                result = await submit()
                break
            except service.HTTPException as exc:
                if exc.status_code != 429 or attempt == 3:
                    raise
                import asyncio

                await asyncio.sleep(config.SHIPPING_API_MIN_INTERVAL_SECONDS + 0.1)
        results.append(result)
        if result["state"] not in {"submitted", "verified"}:
            internal_review(factory, order_id, "shipping_paid_booking_review")
    return {
        **results[0],
        "parcels": results,
        "parcel_count": len(results),
        "wallet_debit_minor": sum(r["wallet_debit_minor"] for r in results),
    }

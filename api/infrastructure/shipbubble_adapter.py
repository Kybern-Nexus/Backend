"""Bounded Shipbubble transport shared by test and live; writes are never retried."""

import json
from decimal import Decimal

import httpx

from api.modules.shipping.provider import ShippingUnavailable

from .shipbubble import ShipbubbleConfig


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Ambiguous response")
        result[key] = value
    return result


def invalid(value):
    raise ValueError("Invalid provider number")


class ShipbubblePreparation:
    def __init__(self, config, *, transport=None):
        source = ShipbubbleConfig(
            config.SHIPBUBBLE_API_KEY.get_secret_value(), config.SHIPBUBBLE_API_BASE_URL
        )
        self.client = httpx.AsyncClient(
            base_url=source.base_url.rstrip("/") + "/",
            headers={
                "Authorization": "Bearer " + source.api_key,
                "Accept": "application/json",
            },
            follow_redirects=False,
            timeout=httpx.Timeout(config.SHIPPING_TIMEOUT_SECONDS, connect=5),
            transport=transport,
        )

    async def close(self):
        await self.client.aclose()

    async def request(self, method, path, *, body=None, expected=dict):
        try:
            async with self.client.stream(
                method, path, **({"json": body} if body is not None else {})
            ) as response:
                try:
                    retry = int(response.headers.get("retry-after", "30"))
                except ValueError:
                    retry = 30
                if response.status_code != 200:
                    raise ShippingUnavailable(response.status_code, retry)
                raw = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=4096):
                    if len(raw) + len(chunk) > 524288:
                        raise ShippingUnavailable()
                    raw.extend(chunk)
                result = json.loads(
                    raw,
                    parse_float=Decimal,
                    parse_constant=invalid,
                    object_pairs_hook=unique,
                )
                if (
                    not isinstance(result, dict)
                    or result.get("status") != "success"
                    or (expected is not None and not isinstance(result.get("data"), expected))
                ):
                    raise ShippingUnavailable()
                return result if expected is None else result["data"]
        except (httpx.HTTPError, ValueError, RecursionError):
            raise ShippingUnavailable() from None

    async def categories(self):
        raw = await self.request("GET", "shipping/labels/categories", expected=list)
        if len(raw) > 200 or any(not isinstance(x, dict) for x in raw):
            raise ValueError("Invalid provider category list")
        return [{"id": x.get("category_id"), "name": x.get("category")} for x in raw]

    async def validate_address(self, body):
        raw = await self.request("POST", "shipping/address/validate", body=body)
        return canonical_address(raw)

    async def rates(self, body):
        from decimal import Decimal

        request = {
            "sender_address_code": body["origin_reference"],
            "reciever_address_code": body["destination_reference"],
            "category_id": body["category_id"],
            "pickup_date": body["pickup_date"],
            "service_type": body["service_type"],
            "package_items": [
                {
                    "name": x["name"],
                    "description": x["description"],
                    "unit_weight": x["unit_weight_kg"],
                    "unit_amount": f"{Decimal(x['unit_amount_minor']) / 100:.2f}",
                    "quantity": str(x["quantity"]),
                }
                for x in body["package_items"]
            ],
            "package_dimension": {
                k: float(v) for k, v in body["dimensions_cm"].items()
            },
        }
        raw = await self.request("POST", "shipping/fetch_rates", body=request)
        return canonical_rates(raw)

    async def book(self, body):
        selection = body["selection"]
        raw = await self.request(
            "POST",
            "shipping/labels",
            body={
                "request_token": body["quote_token"],
                "courier_id": selection["courier_id"],
                "service_code": selection["service_code"],
                "is_cod_label": False,
                "duties_paid": False,
            },
        )
        return canonical_shipment(raw)

    async def cancel(self, reference):
        import re

        if not isinstance(reference, str) or not re.fullmatch(r"SB-[A-Za-z0-9-]{1,90}", reference):
            raise ValueError("Invalid shipment reference")
        # The documented acknowledgment has no data; it is not final cancellation proof.
        await self.request("POST", "shipping/labels/cancel/" + reference, expected=None)

    async def shipment(self, reference):
        import re

        if not re.fullmatch(r"SB-[A-Za-z0-9-]{1,90}", reference):
            raise ValueError("Invalid shipment reference")
        result = await self.request(
            "GET", "shipping/labels/list/" + reference, expected=(dict, list)
        )
        rows = result if isinstance(result, list) else result.get("results")
        if (
            not isinstance(rows, list)
            or len(rows) != 1
            or not isinstance(rows[0], dict)
            or rows[0].get("order_id") != reference
        ):
            raise ShippingUnavailable()
        return canonical_shipment(rows[0])


def canonical_address(raw):
    if (
        not isinstance(raw, dict)
        or type(raw.get("address_code")) is not int
        or raw["address_code"] <= 0
    ):
        raise ValueError("Invalid provider address")
    return {
        "provider_reference": raw["address_code"],
        "formatted_address": raw.get("formatted_address"),
        "country": raw.get("country_code"),
        "city": raw.get("city"),
        "state": raw.get("state"),
        "source": raw,
    }


def canonical_rates(raw):
    from api.modules.shipping.money import minor_from_major

    if (
        not isinstance(raw, dict)
        or not isinstance(raw.get("request_token"), str)
        or not isinstance(raw.get("couriers"), list)
    ):
        raise ValueError("Invalid provider rates")  # noqa: TRY004 -- invalid external response contract
    options = []
    for item in raw["couriers"]:
        if (
            not isinstance(item, dict)
            or type(item.get("courier_id")) not in {str, int}
            or not isinstance(item.get("service_code"), str)
            or item.get("rate_card_currency") != "NGN"
        ):
            raise ValueError("Invalid courier fields")
        options.append(
            {
                "booking_parameters": {
                    "courier_id": item["courier_id"],
                    "service_code": item["service_code"],
                },
                "provider_reference": str(item["courier_id"])
                + ":"
                + item["service_code"],
                "courier_name": item.get("courier_name"),
                "service_type": item.get("service_type"),
                "customer_rate_minor": minor_from_major(item.get("rate_card_amount")),
                "wallet_debit_minor": minor_from_major(item.get("total")),
                "vat_minor": minor_from_major(item.get("vat")),
                "currency": item.get("currency"),
                "pickup_estimate": item.get("pickup_eta"),
                "delivery_estimate": item.get("delivery_eta"),
                "station_address": item["dropoff_station"].get("address")
                if isinstance(item.get("dropoff_station"), dict)
                else None,
            }
        )
    return {"token": raw["request_token"], "options": options, "source": raw}


def canonical_shipment(raw):
    from api.modules.shipping.money import minor_from_major

    if not isinstance(raw, dict):
        raise ValueError("Invalid shipment")
    courier = raw.get("courier")
    tracking = courier.get("tracking_code") if isinstance(courier, dict) else None
    tracking = (
        tracking.strip()
        if isinstance(tracking, str)
        and tracking.isprintable()
        and 0 < len(tracking) <= 100
        else None
    )
    payment = raw.get("payment")
    paid = (
        isinstance(payment, dict)
        and payment.get("type") == "wallet"
        and payment.get("status") == "completed"
        and payment.get("currency") == "NGN"
    )
    debit = None
    fee = None
    if isinstance(payment, dict) and payment.get("currency") == "NGN":
        try:
            fee = minor_from_major(payment.get("shipping_fee"))
        except (ValueError, TypeError):
            pass
    if paid:
        try:
            debit = minor_from_major(payment.get("shipping_fee"))
        except ValueError:
            pass  # Retain the booking reference and raw evidence for review.
    return {
        "provider_reference": raw.get("order_id"),
        # The SB order ID identifies private provider API reads. Only the
        # courier's separately supplied tracking code belongs in tracking UI.
        "tracking_reference": tracking or None,
        "waybill_document": raw.get("waybill_document"),
        "status": raw.get("status"),
        "courier_name": raw["courier"].get("name")
        if isinstance(raw.get("courier"), dict)
        else None,
        "origin_address": raw["ship_from"].get("address")
        if isinstance(raw.get("ship_from"), dict)
        else None,
        "destination_address": raw["ship_to"].get("address")
        if isinstance(raw.get("ship_to"), dict)
        else None,
        "wallet_debit_minor": debit,
        # Shipment-list responses do not promise a wallet receipt. Their optional
        # shipping_fee summary must not be relabelled as a new wallet debit.
        "financial_receipt": paid,
        "booking_fee_minor": fee,
        "payment_type": payment.get("type") if isinstance(payment, dict) else None,
        "payment_status": payment.get("status") if isinstance(payment, dict) else None,
        "currency": payment.get("currency") if isinstance(payment, dict) else None,
        "source": raw,
    }

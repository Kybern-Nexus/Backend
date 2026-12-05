"""Shared Payluk checkout with durable submission and canonical quote checks."""

import asyncio
import json
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from api.infrastructure import payluk_basket_plan, payluk_budget as budget
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import (
    PaylukAPIRetryable,
    PaylukAPIUnavailable,
    StagingAPI,
    identifier,
    minor_units,
    payment_token,
)
from api.infrastructure.payluk_capture_workflow import start_capture
from api.infrastructure.payluk_crypto import open_payload, seal
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
from api.infrastructure.payluk_escrows import aad as escrow_aad
from api.infrastructure.payluk_escrows import current
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_milestone_contract import (
    CommittedWrite,
    MilestoneSpec,
    create_digest,
    create_milestone,
)
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import (
    bind_attempt,
    credential_scope,
    escrow_purpose,
)
from api.modules.commerce.allocation import allocate_delivery
from api.infrastructure.payluk_persistence import (
    eligible_user,
    profile_digest,
    staging_config,
    user_profile,
)
from api.infrastructure.payluk_checkout_models import PaylukOrderCheckout as Checkout
from api.infrastructure.payluk_sessions import dispatch_session, read_session
from api.modules.commerce import orders, payments
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.service import reject
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User


def enabled(config):
    provider = staging_config(config, "PAYLUK_SANDBOX_CHECKOUT_ENABLED")
    if provider.environment == "live" and not config.PAYLUK_FINANCIAL_TERMS_ACCEPTED:
        raise ValueError("Payluk financial terms require accepted provider confirmation")
    return provider


def binding(db, user_id, config):
    user = db.get(User, user_id)
    row = db.scalar(
        select(PaylukCustomerBinding).where(
            PaylukCustomerBinding.user_id == user_id,
            PaylukCustomerBinding.environment == provider_environment(config),
            PaylukCustomerBinding.merchant_id == config.PAYLUK_MERCHANT_ID,
            PaylukCustomerBinding.state == "verified",
        )
    )
    if not eligible_user(user) or not row:
        reject("Buyer and merchant must finish Payluk profile setup first")
    if row.profile_digest != profile_digest(user_profile(user), user_id, config):
        reject("Payment profile changed. Review your Payluk profile setup")
    return row


def context(db, buyer, order_id, config):
    order = orders.owned(db, buyer, order_id, lock=True)
    items = order.snapshot["items"]
    fulfilment_info = order.snapshot.get("fulfilment") or {}
    delivery_minor = (
        order.snapshot.get("fulfilment_fee_minor") or 0
        if fulfilment_info.get("method") == "delivery"
        else 0
    )
    if not items or order.snapshot.get("store_credit") or type(delivery_minor) is not int or delivery_minor < 0:
        reject("Checkout needs at least one order line, no store credit, and valid delivery terms")
    if len(items) == 1:
        if (
            order.snapshot.get("known_total_minor") != items[0]["total_minor"] + delivery_minor
            or items[0]["total_minor"] < config.PAYLUK_STANDARD_MINIMUM_MINOR
        ):
            reject(
                "Checkout needs one order line, no store credit, and at least ₦1,000"
            )
    else:
        try:
            payluk_basket_plan.build(
                order.snapshot, minimum_minor=config.PAYLUK_STANDARD_MINIMUM_MINOR
            )
        except ValueError as error:
            reject(str(error))
    merchant = db.get(Store, order.store_id).owner_id
    if merchant == buyer:
        reject("Use a separate buyer account to pay your store")
    customers = [binding(db, uid, config) for uid in (buyer, merchant)]
    if customers[0].customer_id == customers[1].customer_id:
        reject("Buyer and merchant payment profiles must be different")
    digest = payments.fingerprint(
        {
            "snapshot": order.snapshot,
            "terms": order.financial_terms,
            "customers": [r.customer_id for r in customers],
            "profiles": [r.profile_digest for r in customers],
        }
    )
    return order, customers, digest


def aad(row):
    return f"payluk:sandbox:v1:{row.order_id}:{row.client_id}:{row.context_digest}:{row.credential_scope}"


async def advance(
    factory, buyer, order_id, client_id, config, *, adapter=None, checkout_adapter=None
):
    provider = enabled(config)
    scope = credential_scope(config)
    with factory.begin() as db:
        order, customers, digest = context(db, buyer, order_id, config)
        row = db.get(Checkout, order_id)
        if row:
            if row.context_digest != digest or row.credential_scope != scope:
                reject(
                    "Checkout context changed; the existing payment needs review"
                )
            # One durable checkout per order, irrespective of a refreshed browser client key.
            if row.state in {"submitting", "unknown", "review"}:
                return {
                    "state": row.state,
                    "message": "The existing checkout needs confirmation or review. No new payment was submitted.",
                }
            attempt_id = row.attempt_id
            phase = row.state
        else:
            if order.status != "unpaid" or order.expires_at <= utcnow():
                reject("Order is no longer available for payment")
            validation = orders.validate(db, buyer, order_id)
            if validation["status"] != "current":
                reject("Review order availability before payment")
            lease, _due = budget.reserve(db, config)
            if not lease:
                return {
                    "state": "preparing",
                    "message": "Provider checks are busy. Continue shortly.",
                }
            row = Checkout(
                order_id=order_id,
                client_id=client_id,
                context_digest=digest,
                credential_scope=scope,
                state="submitting",
                created_at=utcnow(),
            )
            db.add(row)
            phase, attempt_id = "create", None
            fulfilment_info = order.snapshot.get("fulfilment") or {}
            delivery_minor = (
                order.snapshot.get("fulfilment_fee_minor") or 0
                if fulfilment_info.get("method") == "delivery"
                else 0
            )
            items = order.snapshot["items"]
            amount, additional_fee, seller, purpose = (
                sum(item["total_minor"] for item in items),
                delivery_minor,
                customers[1].customer_id,
                escrow_purpose(order),
            )
            basket_plan = (
                payluk_basket_plan.build(
                    order.snapshot, minimum_minor=config.PAYLUK_STANDARD_MINIMUM_MINOR
                )
                if len(items) >= 2
                else None
            )
    if phase == "create":
        api = adapter or StagingAPI(provider)
        data, state, cooldown, retryable = None, "unknown", 0, False
        try:
            if basket_plan is not None:
                spec = MilestoneSpec(
                    plan=basket_plan,
                    seller_id=seller,
                    purpose=purpose,
                    max_delivery_days=7,
                )
                fence = CommittedWrite(row.client_id, create_digest(spec))
                record = await asyncio.wait_for(
                    create_milestone(api, spec, fence=fence),
                    config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
            else:
                record = await asyncio.wait_for(
                    api.create_standard(
                        seller_id=seller,
                        amount_minor=amount,
                        purpose=purpose,
                        max_delivery_days=7,
                    ),
                    config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
            tok = payment_token(record.data.get("paymentToken"))
            identifier(record.data.get("id"))
            if additional_fee > 0:
                if adapter is None:
                    await asyncio.sleep(6.2)
                record = await asyncio.wait_for(
                    api.set_additional_fee(tok, additional_fee),
                    config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
            data = canonical(record.data)
            identifier(record.data.get("id"))
            payment_token(record.data.get("paymentToken"))
            state = "received"
        except PaylukAPIRetryable as error:
            cooldown = error.retry_after
            retryable = True
        except PaylukAPIUnavailable as error:
            cooldown = error.retry_after
        except Exception:  # noqa: BLE001 -- preserve the committed one-POST fence
            cooldown = 60
        finally:
            if adapter is None:
                await api.close()
            budget.release(factory, config, lease, retry_after=cooldown)
        with factory.begin() as db:
            orders.owned(db, buyer, order_id, lock=True)
            row = db.get(Checkout, order_id, with_for_update=True)
            if retryable and row is not None and row.encrypted_response is None:
                db.delete(row)
                return {
                    "state": "preparing",
                    "message": "Provider is busy with another operation. Please try again in a few seconds.",
                }
            row.state = state
            if data is not None:
                row.encrypted_response = seal(data.encode(), aad(row), config)
        return {
            "state": "preparing" if state == "received" else state,
            "message": "Payment prepared. Continue to verify its quote."
            if state == "received"
            else "Checkout result needs review. No automatic resubmission.",
        }
    if phase == "received":
        # Read the exact escrow again before constructing any trusted application quote.
        with factory.begin() as db:
            order, customers, digest = context(db, buyer, order_id, config)
            row = db.get(Checkout, order_id, with_for_update=True)
            if row.attempt_id:
                return {
                    "state": "preparing",
                    "message": "Continue the existing checkout.",
                }
            saved = json.loads(open_payload(row.encrypted_response, aad(row), config))
            lease, _due = budget.reserve(db, config)
            if not lease:
                return {
                    "state": "preparing",
                    "message": "Continue shortly while provider checks are paced.",
                }
            seller = customers[1].customer_id
        api = adapter or StagingAPI(provider)
        cooldown = 0
        try:
            record = await api.escrow(saved["paymentToken"], customer_id=seller)
        except PaylukAPIUnavailable as error:
            cooldown = error.retry_after
            reject(
                "Provider quote check is temporarily unavailable. Continue the same checkout later",
                503,
            )
        finally:
            if adapter is None:
                await api.close()
            budget.release(factory, config, lease, retry_after=cooldown)
        with factory.begin() as db:
            order, customers, digest = context(db, buyer, order_id, config)
            row = db.get(Checkout, order_id, with_for_update=True)
            if row.attempt_id:
                return {
                    "state": "preparing",
                    "message": "Continue the existing checkout.",
                }
            if row.context_digest != digest or row.credential_scope != scope:
                reject("Checkout changed; review required")
            if (
                record.data.get("id") != saved["id"]
                or record.data.get("paymentToken") != saved["paymentToken"]
            ):
                reject("Provider checkout correlation needs review")
            items = order.snapshot["items"]
            fee = minor_units(record.data.get("fee"))
            if len(items) == 1:
                key = items[0]["key"]
                provider_fees = {key: fee}
                zero_taxes = {key: 0}
            else:
                provider_fees = allocate_delivery(
                    fee,
                    {
                        item["key"]: item.get("agreed_total_minor", item["total_minor"])
                        for item in items
                    },
                )
                zero_taxes = {item["key"]: 0 for item in items}
            # Sandbox only: preserve the returned aggregate fee; zero additional taxes
            # are a test assumption, not production fee/tax contract acceptance.
            quote = payments.TrustedCheckoutQuote(
                provider="payluk",
                quote_id="payluk-" + str(order_id),
                protocol="capture_then_allocate_or_recover",
                expires_at=min(order.expires_at, utcnow() + timedelta(minutes=15)),
                provider_fees=provider_fees,
                buyer_taxes=zero_taxes,
                seller_taxes=zero_taxes,
            )
            result = payments.create_attempt(db, buyer, order_id, row.client_id, quote)
            attempt_id = result["id"]
            from uuid import UUID

            attempt_id = UUID(attempt_id)
            _, _, _, _, command = current(db, buyer, attempt_id, config, 7)
            dispatch = PaylukEscrowDispatch(
                attempt_id=attempt_id,
                merchant_id=config.PAYLUK_MERCHANT_ID,
                environment=provider_environment(config),
                credential_scope=scope,
                command_digest=command,
                claim_id=uuid4(),
                state="received",
                max_delivery_days=7,
                read_attempts=1,
                submitted_at=row.created_at,
                updated_at=utcnow(),
            )
            dispatch.encrypted_response = seal(
                canonical(saved).encode(), escrow_aad(dispatch), config
            )
            db.add(dispatch)
            db.flush()
            bind_attempt(db, buyer, attempt_id, record, config=config)
            dispatch.state = "bound"
            row.attempt_id, row.state = attempt_id, "bound"
        return {
            "state": "preparing",
            "message": "Quote verified. Continue to open Payluk checkout.",
        }
    with factory() as db:
        attempt = db.get(PaymentAttempt, attempt_id)
        order = orders.owned(db, buyer, order_id)
        if (
            attempt.state not in {"created", "pending", "unknown"}
            or order.status != "payment_pending"
        ):
            return {
                "state": order.status,
                "message": "Refresh this order to see the confirmed result.",
            }
    result = await dispatch_session(
        factory, buyer, attempt_id, config=config, adapter=checkout_adapter
    )
    if result["state"] == "created":
        with factory.begin() as db:
            session = read_session(db, buyer, attempt_id, config=config)
            start_capture(db, buyer, attempt_id, config=config)
            return {
                "state": "ready",
                "session": session.session,
                "public_key": config.PAYLUK_PUBLIC_KEY.get_secret_value(),
                "widget_url": config.PAYLUK_CHECKOUT_WIDGET_URL,
                "message": "Close checkout and refresh the order to confirm your payment status.",
            }
    return {
        "state": "preparing" if result["state"] == "deferred" else result["state"],
        "message": "Continue shortly."
        if result["state"] == "deferred"
        else "Checkout needs confirmation or review. Do not pay again.",
    }

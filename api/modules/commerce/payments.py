"""Trusted adapter boundary and atomic stock/payment coordination; no live adapter."""

from decimal import Decimal
from typing import Literal, Annotated
from uuid import UUID, uuid4
import hashlib
import json
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, model_validator
from sqlalchemy import select, text as sql_text
from sqlalchemy.dialects.postgresql import insert
from fastapi import HTTPException
from api.modules.catalog.models import CatalogProduct, CatalogVariant, CatalogUnit
from api.modules.catalog.precision import decimal_quantity, converted, MAX_MONEY
from api.modules.catalog.observability import observed
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import StoreStatus
from api.infrastructure.identity.sessions import eligible
from . import orders, reservations, benefits
from .allocation import item_commission
from .order_models import CheckoutOrder
from .payment_models import (
    PaymentAttempt,
    PaymentReceipt,
    PaymentRecovery,
    StockAllocation,
    OrderAgreement,
)
from .reservation_models import StockReservation
from .service import reject

Money = Annotated[int, Field(strict=True, ge=0, le=MAX_MONEY)]


class TrustedCheckoutQuote(BaseModel):
    """Only a verified provider/tax adapter constructs this; never an HTTP body.

    Both tax sides and every fee allocation are explicit, including confirmed
    zero values. No tax rate, custody/refund capability or provider fee is guessed.
    """

    model_config = ConfigDict(extra="forbid")
    provider: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,59}$")
    quote_id: str = Field(min_length=1, max_length=100)
    protocol: Literal["capture_then_allocate_or_recover"]
    expires_at: AwareDatetime
    provider_fees: dict[str, Money]
    buyer_taxes: dict[str, Money]
    seller_taxes: dict[str, Money]

    @model_validator(mode="after")
    def exact(self):
        for values in [self.provider_fees, self.buyer_taxes, self.seller_taxes]:
            if (
                not values
                or any(
                    type(v) is not int or not 0 <= v <= MAX_MONEY
                    for v in values.values()
                )
                or sum(values.values()) > MAX_MONEY
            ):
                raise ValueError("Explicit bounded integer allocations are required")
        return self


class TrustedObservation(BaseModel):
    """A signature-verified, canonical provider result; not a public schema."""

    model_config = ConfigDict(extra="forbid")
    provider: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,59}$")
    reference: str = Field(min_length=1, max_length=80)
    event_id: str = Field(min_length=1, max_length=200)
    charge_id: str = Field(min_length=1, max_length=100)
    outcome: Literal["captured", "failed", "refunded"]
    amount_minor: int = Field(strict=True, ge=0, le=MAX_MONEY)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    funded_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def timestamp(self):
        if self.outcome == "captured" and self.funded_at is None:
            raise ValueError("Authoritative funding time is required")
        return self


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def allocations(db, order, quote, at):
    keys = {line["key"] for line in order.snapshot["items"]}
    if any(
        set(getattr(quote, field)) != keys
        for field in ["provider_fees", "buyer_taxes", "seller_taxes"]
    ):
        reject("Complete confirmed fee and tax allocations are required")
    merchant = db.get(Store, order.store_id).owner_id
    benefit = benefits.merchant_status(db, merchant, at=at)
    if benefit["status"] not in {
        "not_on_verified_waitlist",
        "not_eligible",
        "waiver_active",
        "waiver_expired",
    }:
        reject("Commission eligibility needs authoritative review")
    result = []
    for line in order.snapshot["items"]:
        key = line["key"]
        basis = line.get("agreed_total_minor", line["total_minor"])
        commission = item_commission(basis, waiver_eligible=benefit["waiver_active"])
        net = (
            line["total_minor"]
            - commission
            - quote.provider_fees[key]
            - quote.seller_taxes[key]
        )
        if net < 0:
            reject("Selected credit leaves insufficient cash for confirmed fees, taxes and commission" if order.snapshot.get("store_credit") else "Promotion cannot cover confirmed fees, taxes and commission")
        result.append(
            {
                "line_key": key,
                "commission_basis_minor": basis,
                "commission_basis_points": 0 if benefit["waiver_active"] else 500,
                "commission_minor": commission,
                "provider_fee_minor": quote.provider_fees[key],
                "buyer_tax_minor": quote.buyer_taxes[key],
                "seller_tax_minor": quote.seller_taxes[key],
                "net_merchandise_minor": net,
            }
        )
    return result


def dto(attempt, order):
    return {
        "id": str(attempt.id),
        "state": attempt.state,
        "order_status": order.status,
        "payment_ready": False,
        "stock_secured": order.status == "paid",
    }


@observed("payment.coordinate")
def create_attempt(
    db, buyer_id, order_id, client_id, quote: TrustedCheckoutQuote, *, now=None
):
    now = reservations.instant(now)
    order = orders.owned(db, buyer_id, order_id, lock=True)
    payload = quote.model_dump(mode="json")
    digest = fingerprint(payload)
    old = db.scalar(
        select(PaymentAttempt).where(
            PaymentAttempt.order_id == order.id, PaymentAttempt.client_id == client_id
        )
    )
    if old:
        if old.fingerprint != digest:
            reject("This payment command changed")
        return dto(old, order)
    if order.status != "unpaid" or order.expires_at <= now:
        reject("Order is no longer available for payment")
    if not now < quote.expires_at <= order.expires_at:
        reject("Payment quote expired or exceeds the order deadline")
    if db.scalar(
        select(PaymentRecovery.attempt_id)
        .join(PaymentAttempt)
        .where(PaymentAttempt.order_id == order.id, PaymentRecovery.state == "open")
        .limit(1)
    ):
        reject("An existing payment needs recovery before retrying")
    if db.scalar(
        select(PaymentAttempt.id).where(
            PaymentAttempt.order_id == order.id,
            PaymentAttempt.state.in_(
                ["created", "pending", "unknown", "review", "refund_required"]
            ),
        )
    ):
        reject("Resolve the existing payment result before retrying")
    from . import store_credit
    store_credit.reserve(db, order)
    checked = orders.validate(db, buyer_id, order_id, now=now)
    if checked["status"] != "current":
        reject("Order selections changed; review them before payment")
    store_credit.validate_reserved(db, order)
    allocations(db, order, quote, now)
    total = order.snapshot["known_total_minor"]
    if total is None:
        reject("Confirmed fulfilment charges are required")
    total += sum(quote.buyer_taxes.values())
    if not 0 < total <= MAX_MONEY:
        reject("Payment total is unsupported")
    payload["payable_total_minor"] = total
    attempt = PaymentAttempt(
        order_id=order.id,
        client_id=client_id,
        provider=quote.provider,
        reference="mp-" + uuid4().hex,
        quote=payload,
        fingerprint=digest,
        state="created",
        created_at=now,
        expires_at=quote.expires_at,
    )
    db.add(attempt)
    order.status = "payment_pending"
    db.flush()
    return dto(attempt, order)


def dispatch_result(db, attempt_id, *, uncertain=False):
    """Called after adapter dispatch; timeout is never treated as failed payment."""
    stub = db.get(PaymentAttempt, attempt_id)
    if not stub:
        reject("Payment unavailable", 404)
    owner = db.get(CheckoutOrder, stub.order_id).buyer_id
    db.scalar(
        select(User)
        .where(User.id == owner)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == stub.order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    attempt = db.scalar(
        select(PaymentAttempt)
        .where(PaymentAttempt.id == attempt_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if attempt.state in {"created", "pending", "unknown"}:
        attempt.state = "unknown" if uncertain else "pending"
        db.flush()
    return dto(attempt, order)


def recovery(db, attempt, order, obs, reason, now, *, manual=False):
    case = db.get(PaymentRecovery, (attempt.id, obs.charge_id))
    if not case:
        case = PaymentRecovery(
            attempt_id=attempt.id,
            charge_id=obs.charge_id,
            currency=obs.currency,
            kind="manual_review" if manual else "refund_required",
            reason=reason,
            amount_minor=obs.amount_minor,
            state="open",
            created_at=now,
        )
        db.add(case)
    if attempt.state not in {"confirmed", "refunded", "refund_required"}:
        attempt.state = "review" if manual else "refund_required"
    if not manual and attempt.settled_terms is None:
        attempt.settled_terms = {
            "authority": "recovery_only",
            "charge_id": obs.charge_id,
        }
    if not manual and order.status not in {"paid", "refunded", "refund_required"}:
        order.status = "refund_required"
        reservations.release_order(db, order.id, now=now)
    db.flush()


def allocate_stock(db, order, now):
    lines = order.snapshot["items"]
    grouped = {}
    for line in lines:
        vid = UUID(line["variant_id"])
        grouped[vid] = grouped.get(vid, Decimal(0)) + decimal_quantity(
            line["base_quantity"]
        )
    # Lock all products then all variants in stable order, matching checkout.
    products = sorted({UUID(line["product_id"]) for line in lines}, key=str)
    product_rows = {
        row.id: row
        for row in db.scalars(
            select(CatalogProduct)
            .where(CatalogProduct.id.in_(products))
            .order_by(CatalogProduct.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    variant_rows = {
        row.id: row
        for row in db.scalars(
            select(CatalogVariant)
            .where(CatalogVariant.id.in_(grouped))
            .order_by(CatalogVariant.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    store = db.get(Store, order.store_id)
    if (
        not store
        or store.deleted_at
        or store.store_status != StoreStatus.ACTIVE
        or not store.accepting_orders
    ):
        reject("Store unavailable")
    holds = list(
        db.scalars(
            select(StockReservation)
            .join(
                OrderAgreement,
                OrderAgreement.agreement_id == StockReservation.agreement_id,
            )
            .where(OrderAgreement.order_id == order.id)
            .order_by(StockReservation.variant_id, StockReservation.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    credit = {}
    for hold in holds:
        if hold.state == "active":
            if hold.expires_at <= now:
                reservations.release(db, hold.id, now=now)
            else:
                credit[hold.variant_id] = (
                    credit.get(hold.variant_id, Decimal(0)) + hold.quantity_base
                )
    for line in lines:
        pid, vid, uid = (
            UUID(line[key]) for key in ["product_id", "variant_id", "unit_id"]
        )
        product, variant, unit = (
            product_rows.get(pid),
            variant_rows.get(vid),
            db.get(CatalogUnit, uid),
        )
        if (
            not product
            or product.store_id != order.store_id
            or product.state != "published"
            or not variant
            or variant.product_id != pid
            or not variant.active
            or not unit
            or not unit.active
            or unit.variant_id != vid
        ):
            reject("Product selection unavailable")
        if (
            converted(decimal_quantity(line["quantity"]), unit.base_units_per_unit)
            != decimal_quantity(line["base_quantity"])
            or (" · ".join(variant.attributes.values()) or "Standard")
            != line["variant_name"]
        ):
            reject("Product selection changed")
    for vid, quantity in grouped.items():
        variant = variant_rows[vid]
        if quantity > variant.on_hand_base - variant.reserved_base + credit.get(
            vid, Decimal(0)
        ):
            reject("Stock unavailable after payment")
    for vid, quantity in grouped.items():
        variant = variant_rows[vid]
        variant.on_hand_base -= quantity
        variant.reserved_base -= credit.get(vid, Decimal(0))
        variant.version += 1
        db.add(
            StockAllocation(
                order_id=order.id,
                variant_id=vid,
                quantity_base=quantity,
                created_at=now,
            )
        )
    for product in product_rows.values():
        product.version += 1
    for hold in holds:
        if hold.state == "active":
            hold.state = "consumed"
            reservations.event(db, hold, variant_rows[hold.variant_id], "consumed", now)
    db.flush()


def _observe(db, obs: TrustedObservation, *, now=None, capture_recovery_reason=None):
    """No route calls this until an authenticated provider adapter is verified."""
    now = reservations.instant(now)
    stub = db.scalar(
        select(PaymentAttempt).where(
            PaymentAttempt.provider == obs.provider,
            PaymentAttempt.reference == obs.reference,
        )
    )
    if not stub:
        reject("Unknown payment reference", 404)
    owner = db.get(CheckoutOrder, stub.order_id).buyer_id
    db.scalar(
        select(User)
        .where(User.id == owner)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == stub.order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    attempt = db.scalar(
        select(PaymentAttempt)
        .where(PaymentAttempt.id == stub.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    # A charge seen on different references must never fulfil two orders.
    db.execute(
        sql_text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "payment-charge:" + obs.provider + ":" + obs.charge_id},
    )
    other = db.scalar(
        select(PaymentReceipt)
        .where(
            PaymentReceipt.provider == obs.provider,
            PaymentReceipt.charge_id == obs.charge_id,
            PaymentReceipt.attempt_id != attempt.id,
            PaymentReceipt.outcome.in_(["captured", "refunded"]),
        )
        .limit(1)
    )
    payload = obs.model_dump(mode="json")
    digest = fingerprint(payload)
    inserted = db.scalar(
        insert(PaymentReceipt)
        .values(
            id=uuid4(),
            attempt_id=attempt.id,
            provider=obs.provider,
            event_id=obs.event_id,
            fingerprint=digest,
            outcome=obs.outcome,
            charge_id=obs.charge_id,
            amount_minor=obs.amount_minor,
            currency=obs.currency,
            received_at=now,
        )
        .on_conflict_do_nothing(index_elements=["provider", "event_id"])
        .returning(PaymentReceipt.id)
    )
    if inserted is None:
        previous = db.scalar(
            select(PaymentReceipt).where(
                PaymentReceipt.provider == obs.provider,
                PaymentReceipt.event_id == obs.event_id,
            )
        )
        if previous.fingerprint != digest:
            reject("Conflicting payment event", 409)
        return dto(attempt, order)
    expected = attempt.quote["payable_total_minor"]
    if other or (
        obs.outcome != "failed"
        and (obs.currency != "NGN" or obs.amount_minor != expected)
    ):
        recovery(
            db,
            attempt,
            order,
            obs,
            "charge_conflict" if other else "amount_or_currency_mismatch",
            now,
            manual=True,
        )
        return dto(attempt, order)
    orphan = db.get(PaymentRecovery, (attempt.id, "system:unconfirmed"))
    if orphan and orphan.state == "open":
        orphan.state = "resolved"
        orphan.resolved_at = now
    if obs.outcome == "failed":
        if attempt.state in {"created", "pending", "unknown"}:
            attempt.state = "failed"
            if order.status == "payment_pending":
                order.status = "unpaid"
        db.flush()
        return dto(attempt, order)
    case = db.get(PaymentRecovery, (attempt.id, obs.charge_id))
    if obs.outcome == "refunded":
        if (
            case
            and case.kind == "refund_required"
            and case.state == "open"
            and case.amount_minor == obs.amount_minor
            and case.currency == obs.currency
        ):
            case.state = "resolved"
            case.resolved_at = now
            if attempt.state == "refund_required":
                attempt.state = "refunded"
            if order.status == "refund_required":
                order.status = "refunded"
        else:
            recovery(db, attempt, order, obs, "unexpected_refund", now, manual=True)
        db.flush()
        return dto(attempt, order)
    if attempt.state in {"confirmed", "refund_required", "refunded"}:
        settled_charge = (attempt.settled_terms or {}).get("charge_id")
        if settled_charge and settled_charge != obs.charge_id:
            recovery(db, attempt, order, obs, "duplicate_charge", now)
        return dto(attempt, order)
    if (
        case
        and case.kind == "manual_review"
        and case.state == "open"
        and case.reason != "unexpected_refund"
    ):
        return dto(attempt, order)
    prior_refund = db.scalar(
        select(PaymentReceipt)
        .where(
            PaymentReceipt.attempt_id == attempt.id,
            PaymentReceipt.charge_id == obs.charge_id,
            PaymentReceipt.outcome == "refunded",
            PaymentReceipt.amount_minor == expected,
            PaymentReceipt.currency == "NGN",
        )
        .limit(1)
    )
    if prior_refund:
        attempt.state = "refunded"
        reservations.release_order(db, order.id, now=now)
        if order.status in {"unpaid", "payment_pending", "refund_required"}:
            order.status = "refunded"
        if case:
            case.state = "resolved"
            case.resolved_at = now
        db.flush()
        return dto(attempt, order)
    if (
        not attempt.created_at <= obs.funded_at <= attempt.expires_at
        or obs.funded_at > now
    ):
        recovery(db, attempt, order, obs, "funding_outside_deadline", now)
        return dto(attempt, order)
    if order.status not in {"unpaid", "payment_pending"}:
        recovery(db, attempt, order, obs, "order_no_longer_payable", now)
        return dto(attempt, order)
    buyer = db.get(User, order.buyer_id)
    if not buyer or not eligible(buyer):
        recovery(db, attempt, order, obs, "buyer_unavailable", now)
        return dto(attempt, order)
    if capture_recovery_reason is not None:
        recovery(db, attempt, order, obs, capture_recovery_reason, now)
        return dto(attempt, order)
    quote = TrustedCheckoutQuote.model_validate(
        {k: v for k, v in attempt.quote.items() if k != "payable_total_minor"}
    )
    try:
        from . import store_credit
        store_credit.validate_reserved(db, order)
        terms = allocations(db, order, quote, obs.funded_at)
        with db.begin_nested():
            allocate_stock(db, order, now)
    except HTTPException:
        recovery(db, attempt, order, obs, "stock_or_commercial_shortfall", now)
        return dto(attempt, order)
    attempt.settled_terms = {
        "authority": "confirmed_payment",
        "charge_id": obs.charge_id,
        "commission_locked_at": obs.funded_at.isoformat(),
        "items": terms,
        "payable_total_minor": expected,
        "currency": "NGN",
    }
    attempt.state = "confirmed"
    order.status = "paid"
    db.flush()
    return dto(attempt, order)


@observed("payment.coordinate")
def observe(db, obs: TrustedObservation, *, now=None, capture_recovery_reason=None):
    """Stock, payment evidence and accounting commit or roll back together."""
    from . import ledger

    now = reservations.instant(now)
    if capture_recovery_reason is not None and (capture_recovery_reason != "binding_profile_changed" or obs.provider != "payluk" or obs.outcome != "captured"):
        raise ValueError("Unsupported internal capture recovery instruction")
    result = _observe(db, obs, now=now, capture_recovery_reason=capture_recovery_reason)
    from . import store_credit
    observed_attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.provider == obs.provider, PaymentAttempt.reference == obs.reference))
    if observed_attempt:
        store_credit.payment_result(db, observed_attempt)
    ledger.record_result(db, obs, now=now)
    from . import shipments
    attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.provider == obs.provider, PaymentAttempt.reference == obs.reference))
    if attempt and attempt.state == "confirmed":
        shipments.ensure(db, db.get(CheckoutOrder, attempt.order_id), now=now)
    return result


@observed("payment.coordinate")
def reconcile_due(db, *, now=None, limit=100):
    """Persist an operator-visible uncertainty case after a crash/overdue result.

    No external retry, new charge, failure assumption or stock promise is made.
    A later verified observation resolves this synthetic reconciliation marker.
    """
    from sqlalchemy import exists

    now = reservations.instant(now)
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Use a bounded reconciliation batch")
    marker = "system:unconfirmed"
    ids = list(
        db.scalars(
            select(PaymentAttempt.id)
            .where(
                PaymentAttempt.state.in_(["created", "pending", "unknown"]),
                PaymentAttempt.expires_at <= now,
                ~exists().where(
                    PaymentRecovery.attempt_id == PaymentAttempt.id,
                    PaymentRecovery.charge_id == marker,
                ),
            )
            .order_by(PaymentAttempt.expires_at, PaymentAttempt.id)
            .limit(limit)
        )
    )
    count = 0
    for ident in ids:
        stub = db.get(PaymentAttempt, ident)
        order = db.scalar(
            select(CheckoutOrder)
            .where(CheckoutOrder.id == stub.order_id)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        if not order:
            continue
        attempt = db.scalar(
            select(PaymentAttempt)
            .where(PaymentAttempt.id == ident)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        if (
            not attempt
            or attempt.state not in {"created", "pending", "unknown"}
            or db.get(PaymentRecovery, (ident, marker))
        ):
            continue
        attempt.state = "unknown"
        db.add(
            PaymentRecovery(
                attempt_id=ident,
                charge_id=marker,
                currency="NGN",
                kind="manual_review",
                reason="payment_result_overdue",
                amount_minor=attempt.quote["payable_total_minor"],
                state="open",
                created_at=now,
            )
        )
        count += 1
    db.flush()
    return count

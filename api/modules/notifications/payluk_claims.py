"""Notify the buyer after Payluk confirms an open seller claim."""

from uuid import UUID, uuid5

from sqlalchemy import select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import minor_units
from api.infrastructure.payluk_execution_models import PaylukVerification
from api.infrastructure.payluk_models import PaylukWebhookIntake
from api.infrastructure.payluk_order_bindings import historical_expected
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_settlement_guard import canonical_record
from api.modules.commerce import receipts, shipments
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt

EVENT = "notifications.order_release_requested"


def open_claim(data):
    return data.get("state") == "OPENED" and data.get("status") == "CLAIMED"


def publish(db, intake, verification, data, config):
    if intake.event != "escrow.claimed" or not open_claim(data):
        return
    # Different authenticated deliveries can describe the same claim. Lock its
    # immutable binding before inserting the single source event for this escrow.
    binding = db.scalar(
        select(PaylukOrderBinding)
        .where(
            PaylukOrderBinding.environment == intake.environment,
            PaylukOrderBinding.merchant_id == intake.merchant_id,
            PaylukOrderBinding.escrow_id == data["id"],
        )
        .with_for_update()
    )
    if binding is None:
        return
    attempt = db.get(PaymentAttempt, binding.attempt_id)
    if not attempt or attempt.provider != "payluk" or attempt.state != "confirmed":
        return
    order = db.get(CheckoutOrder, attempt.order_id)
    if not order or order.status != "paid":
        return
    try:
        expected = historical_expected(
            db, order.buyer_id, attempt.id, config=config, lock_rows=False
        )
        if (
            expected.token != data.get("paymentToken")
            or expected.merchandise_minor != minor_units(data["amount"])
            or expected.delivery_minor != minor_units(data["additionalFee"])
            or expected.seller_fee_minor != minor_units(data["fee"])
        ):
            return
    except (ValueError, KeyError, TypeError):
        return
    ident = uuid5(attempt.id, EVENT)
    if db.get(OutboxEvent, ident) is None:
        jobs.enqueue(
            db,
            EVENT,
            {
                "verification_id": verification.id,
                "attempt_id": attempt.id,
                "order_id": order.id,
            },
            event_id=ident,
        )


def context(db, event, now, config):
    attempt_id = UUID(event.refs["attempt_id"])
    if event.id != uuid5(attempt_id, EVENT):
        return None
    binding = db.get(PaylukOrderBinding, attempt_id)
    verification = db.get(PaylukVerification, UUID(event.refs["verification_id"]))
    intake = (
        db.get(PaylukWebhookIntake, verification.intake_id) if verification else None
    )
    if (
        not binding
        or not intake
        or intake.event != "escrow.claimed"
        or intake.state != "verified"
        or verification.state != "verified"
        or intake.created_at > now
        or binding.environment != intake.environment
        or binding.environment != provider_environment(config)
        or binding.merchant_id != intake.merchant_id
        or binding.merchant_id != config.PAYLUK_MERCHANT_ID
        or binding.escrow_id != verification.canonical_resource_id
    ):
        return None
    order = db.get(CheckoutOrder, UUID(event.refs["order_id"]))
    paid = shipments.paid_scope(db, order) if order else None
    if not paid or paid[0].id != attempt_id or paid[0].provider != "payluk":
        return None
    if not any(receipts.confirmed(db, item.id) < item.quantity for item in paid[1]):
        return None
    # A more recent canonical read can show the claim has already closed or
    # turned into a dispute while the notification was waiting for delivery.
    latest = db.execute(
        select(PaylukWebhookIntake, PaylukVerification)
        .join(
            PaylukVerification, PaylukVerification.intake_id == PaylukWebhookIntake.id
        )
        .where(
            PaylukWebhookIntake.environment == intake.environment,
            PaylukWebhookIntake.merchant_id == intake.merchant_id,
            PaylukWebhookIntake.event.like("escrow.%"),
            PaylukWebhookIntake.state == "verified",
            PaylukVerification.state == "verified",
            PaylukVerification.canonical_resource_id == binding.escrow_id,
        )
        .order_by(PaylukVerification.updated_at.desc(), PaylukVerification.id.desc())
        .limit(1)
    ).first()
    try:
        if not latest or not open_claim(canonical_record(*latest, config)):
            return None
    except (ValueError, TypeError):
        return None
    return (
        [order.buyer_id],
        "The seller has requested payment release",
        "Confirm receipt or report a problem from your order as soon as possible.",
        {order.buyer_id: f"/orders/{order.id}"},
    )

"""ID-only Celery entry point; execution state and retries remain in PostgreSQL."""

from api.v1.database import registry  # noqa: F401 - register model relationships in worker processes
from celery import Celery
from celery.signals import worker_init, worker_shutdown, setup_logging
from api.infrastructure.jobs.topology import queues, task_queues
from api.infrastructure.jobs.broker import tls_options
from api.v1.utils.config import settings
from api.v1.database.db import SessionLocal
from api.infrastructure.jobs.service import consume, configured_policy

if not settings.BROKER_URL.get_secret_value():
    raise RuntimeError("Worker requires a configured AMQP broker")

policy = configured_policy()
app = Celery("martsplaza", broker=settings.BROKER_URL.get_secret_value())
task_queue, dead_queue = queues(settings)
app.conf.update(
    task_queues=task_queues(settings),
    task_default_queue=settings.TASK_QUEUE,
    task_default_exchange=settings.TASK_EXCHANGE,
    task_default_routing_key=settings.TASK_QUEUE,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_acks_on_failure_or_timeout=False,
    worker_prefetch_multiplier=1,
    broker_transport_options={"confirm_publish": True},
    task_create_missing_queues=False,
    broker_connection_timeout=settings.IO_CONNECT_TIMEOUT_SECONDS,
    broker_connection_retry_on_startup=True,
    broker_connection_max_retries=settings.IO_RETRY_ATTEMPTS,
)
app.conf.broker_use_ssl = tls_options(settings)

# Domain handlers are allowlisted and database-only. Dialogue inference runs in
# its separate recoverable phase after the consumer transaction commits.
from api.modules.search.projection import request_projection
from api.modules.conversations.service import handback
from api.modules.dialogue.queue import accept_event
from api.modules.commerce.receipts import review_deadline
from api.modules.commerce.receipt_reminders import record as record_receipt_reminder
from api.modules.commerce.cancellations import expire as expire_cancellation
from api.modules.commerce.disputes import expire as escalate_dispute
from api.modules.commerce.human_decisions import mature as mature_dispute_decision
from api.modules.commerce.returns import mature as mature_return
from api.modules.commerce.refund_runner import accept_event as refund_work, handoff as refund_handoff
from api.modules.commerce.after_sales_settlement import auto_stock as refund_stock
from api.modules.commerce.release_orchestration import (
    accept_event as accept_release_event,
)
from api.modules.commerce.payout_dispatch import accept_event as accept_payout_event
import api.infrastructure.payluk_payout  # noqa: F401 - registers Payluk payout adapter
import api.infrastructure.payluk_release  # noqa: F401 - registers Payluk release adapter

from api.modules.notifications.events import (
    SOURCE_EVENTS,
    accept_event as notification_source,
)
from api.modules.notifications.runner import accept_event as notification_email
from api.infrastructure.payluk_reconciliation import accept_event as payluk_verify
from api.infrastructure.payluk_capture_workflow import accept_event as payluk_capture

from api.infrastructure.payluk_application import accept_event as payluk_apply

from api.infrastructure.payluk_settlement_poll import accept_event as payluk_poll
from api.infrastructure.payluk_commission_updates import accept_event as payluk_commission
from api.infrastructure.payluk_commission_poll import accept_event as payluk_commission_poll

handlers = {
    "shipping.track": lambda db, event: None,
    "payluk.commission.poll": payluk_commission_poll,
    "payluk.commission.update": payluk_commission,
    "buyer_wallet.funding": lambda db, event: None,
    "buyer_wallet.withdraw": lambda db, event: None,
    "buyer_wallet.refund": lambda db, event: None,
    "payluk.settlement.poll": payluk_poll,
    "payluk.capture.apply": payluk_apply,
    "payluk.capture": payluk_capture,
    "payluk.capture.discover": payluk_capture,
    "payluk.verify": payluk_verify,
    "payluk.recover": payluk_verify,
    **{kind: notification_source for kind in SOURCE_EVENTS},
    "notifications.email": notification_email,
    "notifications.push": notification_email,
    "system.health": lambda db, event: None,
    "commerce.release.review": review_deadline,
    "commerce.receipt.remind_first": record_receipt_reminder,
    "commerce.receipt.remind_final": record_receipt_reminder,
    "commerce.cancellation.expire": refund_handoff(expire_cancellation),
    "commerce.dispute.escalate": escalate_dispute,
    "commerce.dispute.review_due": refund_handoff(mature_dispute_decision),
    "commerce.return.confirmation_due": refund_handoff(mature_return),
    "commerce.refund.prepare": refund_work,
    "commerce.refund.execute": refund_work,
    "commerce.refund.recover": refund_work,
    "commerce.refund.stock": refund_stock,
    "commerce.release.execute": accept_release_event,
    "commerce.release.recover": accept_release_event,
    "commerce.payout.execute": accept_payout_event,
    "commerce.payout.recover": accept_payout_event,
    "catalog.project": request_projection,
    "conversations.handback": handback,
    "dialogue.respond": accept_event,
    "dialogue.recover": accept_event,
}


@app.task(name="martsplaza.execute", bind=True)
def execute(self, event_id):
    try:
        result = consume(
            SessionLocal,
            event_id,
            handlers,
            policy=policy,
            traceparent=(self.request.headers or {}).get("traceparent"),
        )
        if result == "completed":
            import asyncio
            from api.modules.dialogue.runner import process_event

            # External effects must run after the database-only consumer commits.
            # Redelivery is fenced by a durable one-call invocation reservation.
            asyncio.run(process_event(SessionLocal, event_id))
            import api.infrastructure.payluk_payout  # noqa: F401
            from api.modules.commerce.payout_dispatch import (
                process_event as process_payout,
            )

            asyncio.run(process_payout(SessionLocal, event_id))
            from api.modules.commerce.release_orchestration import (
                process_event as process_release,
            )

            asyncio.run(process_release(SessionLocal, event_id))
            from api.modules.commerce.refund_runner import process_event as process_refund
            asyncio.run(process_refund(SessionLocal,event_id))
            from api.modules.notifications.runner import process_event as process_notification
            asyncio.run(process_notification(SessionLocal, event_id))
            from api.infrastructure.payluk_reconciliation import process_event as process_payluk
            asyncio.run(process_payluk(SessionLocal, event_id))
            from api.infrastructure.payluk_capture_workflow import process_event as process_capture
            asyncio.run(process_capture(SessionLocal, event_id))
            from api.infrastructure.payluk_settlement_poll import process_event as process_settlement_poll
            asyncio.run(process_settlement_poll(SessionLocal, event_id))
            from api.infrastructure.payluk_commission_poll import process_event as process_commission_poll
            asyncio.run(process_commission_poll(SessionLocal, event_id))
            from api.modules.buyer_wallet.funding_runner import process_event as process_funding
            asyncio.run(process_funding(SessionLocal, event_id))
            from api.modules.buyer_wallet.runner import process_event as process_wallet
            asyncio.run(process_wallet(SessionLocal, event_id))
            from api.modules.buyer_wallet.refunds import process_event as process_wallet_refund
            asyncio.run(process_wallet_refund(SessionLocal, event_id))
            from api.modules.shipping.tracking import process_event as process_shipping
            asyncio.run(process_shipping(SessionLocal, event_id))
        return result
    except Exception:
        # Broker rejection/DLQ plus visibility-timeout recovery remains possible;
        # avoid logging DB/provider exception bodies through Celery tracebacks.
        raise RuntimeError("Durable execution infrastructure unavailable") from None


@worker_init.connect
def declare_dead_letter_topology(**kwargs):
    with app.connection_for_write() as connection:
        with connection.channel() as channel:
            dead_queue(channel).declare()


@setup_logging.connect
def safe_worker_logging(**kwargs):
    from api.infrastructure.diagnostics import configure_logging

    configure_logging()


@worker_init.connect
def start_worker_telemetry(**kwargs):
    from api.infrastructure.telemetry import configure

    configure(settings)


@worker_shutdown.connect
def stop_worker_telemetry(**kwargs):
    from api.infrastructure.telemetry import shutdown

    shutdown()

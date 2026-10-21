"""ID-only Celery entry point; execution state and retries remain in PostgreSQL."""

from api.v1.database import registry  # noqa: F401 - register model relationships in worker processes
from celery import Celery
from celery.signals import worker_init, worker_shutdown, setup_logging
from api.infrastructure.jobs.topology import queues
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
    task_queues=(task_queue,),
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

handlers = {
    "system.health": lambda db, event: None,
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

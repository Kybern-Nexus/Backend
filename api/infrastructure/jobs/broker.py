"""RabbitMQ adapter: durable queues, JSON IDs and publisher confirms."""

import ssl
from urllib.parse import urlsplit

from kombu import Connection, Producer

from api.infrastructure.telemetry import current_parent, traced_publish

from .topology import event_lane, queues


def tls_options(settings):
    endpoint = urlsplit(settings.BROKER_URL.get_secret_value())
    if endpoint.scheme != "amqps":
        return False
    options = {"cert_reqs": ssl.CERT_REQUIRED, "server_hostname": endpoint.hostname}
    if settings.SERVICE_CA_FILE:
        options["ca_certs"] = settings.SERVICE_CA_FILE
    return options


class ConfirmedPublisher:
    def __init__(self, celery_app, settings):
        self.app, self.settings = celery_app, settings

    @traced_publish
    def publish(self, event):
        settings = self.settings
        task_queue, dead_queue = queues(
            settings,
            "critical"
            if event.event_type == "system.dead_letter"
            else event_lane(event.event_type),
        )
        exchange, dead_exchange = task_queue.exchange, dead_queue.exchange
        with Connection(
            settings.BROKER_URL.get_secret_value(),
            connect_timeout=settings.IO_CONNECT_TIMEOUT_SECONDS,
            transport_options={
                "confirm_publish": True,
                "read_timeout": settings.IO_TIMEOUT_SECONDS,
                "write_timeout": settings.IO_TIMEOUT_SECONDS,
            },
            ssl=self.app.conf.broker_use_ssl or False,
        ) as connection:

            def returned(*args, **kwargs):
                raise RuntimeError("Broker refused routing")

            with Producer(connection, on_return=returned) as producer:
                if event.event_type == "system.dead_letter":
                    producer.publish(
                        {
                            "event_id": str(event.id),
                            "original_event_id": event.refs["original_event_id"],
                        },
                        exchange=dead_exchange,
                        routing_key=settings.DEAD_LETTER_QUEUE,
                        serializer="json",
                        delivery_mode=2,
                        mandatory=True,
                        declare=[dead_queue],
                        retry=False,
                        timeout=settings.IO_TIMEOUT_SECONDS,
                        confirm_timeout=settings.IO_TIMEOUT_SECONDS,
                    )
                else:
                    message = self.app.amqp.create_task_message(
                        str(event.id), "martsplaza.execute", args=[str(event.id)]
                    )
                    if current_parent():
                        message.headers["traceparent"] = current_parent()
                    producer.publish(
                        message.body,
                        headers=message.headers,
                        **message.properties,
                        exchange=exchange,
                        routing_key=task_queue.name,
                        serializer="json",
                        delivery_mode=2,
                        mandatory=True,
                        declare=[dead_queue, task_queue],
                        retry=False,
                        timeout=settings.IO_TIMEOUT_SECONDS,
                        confirm_timeout=settings.IO_TIMEOUT_SECONDS,
                    )

"""Provider-specific queue declarations shared by worker and publisher."""

from kombu import Exchange, Queue


def queues(settings):
    dead_exchange = Exchange(settings.DEAD_LETTER_EXCHANGE, type="direct", durable=True)
    dead = Queue(
        settings.DEAD_LETTER_QUEUE,
        dead_exchange,
        routing_key=settings.DEAD_LETTER_QUEUE,
        durable=True,
        queue_arguments={"x-queue-type": settings.TASK_QUEUE_TYPE},
    )
    task = Queue(
        settings.TASK_QUEUE,
        Exchange(settings.TASK_EXCHANGE, type="direct", durable=True),
        routing_key=settings.TASK_QUEUE,
        durable=True,
        queue_arguments={
            "x-queue-type": settings.TASK_QUEUE_TYPE,
            "x-dead-letter-exchange": settings.DEAD_LETTER_EXCHANGE,
            "x-dead-letter-routing-key": settings.DEAD_LETTER_QUEUE,
        },
    )
    return task, dead

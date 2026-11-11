"""Provider-specific queue declarations shared by worker and publisher."""

from kombu import Exchange, Queue


def queues(settings, lane="critical"):
    dead_exchange = Exchange(settings.DEAD_LETTER_EXCHANGE, type="direct", durable=True)
    dead = Queue(
        settings.DEAD_LETTER_QUEUE,
        dead_exchange,
        routing_key=settings.DEAD_LETTER_QUEUE,
        durable=True,
        queue_arguments={"x-queue-type": settings.TASK_QUEUE_TYPE},
    )
    name = queue_names(settings)[lane]
    task = Queue(
        name,
        Exchange(settings.TASK_EXCHANGE, type="direct", durable=True),
        routing_key=name,
        durable=True,
        queue_arguments={
            "x-queue-type": settings.TASK_QUEUE_TYPE,
            "x-dead-letter-exchange": settings.DEAD_LETTER_EXCHANGE,
            "x-dead-letter-routing-key": settings.DEAD_LETTER_QUEUE,
        },
    )
    return task, dead


def queue_names(settings):
    return {
        "critical": settings.TASK_QUEUE,
        "dialogue": settings.TASK_QUEUE + "." + settings.DIALOGUE_QUEUE_SUFFIX,
        "notifications": settings.TASK_QUEUE + "." + settings.NOTIFICATION_QUEUE_SUFFIX,
        "search": settings.TASK_QUEUE + "." + settings.SEARCH_QUEUE_SUFFIX,
    }


def event_lane(event_type):
    if event_type.startswith("dialogue."):
        return "dialogue"
    if event_type.startswith(("notifications.", "commerce.receipt.remind_")):
        return "notifications"
    if event_type == "catalog.project":
        return "search"
    return "critical"


def task_queues(settings):
    return tuple(queues(settings, lane)[0] for lane in queue_names(settings))

"""Event routing policy, topology durability and invalid lane configuration."""

import pytest
from pydantic import ValidationError

from api.infrastructure.jobs.topology import (
    event_lane,
    queue_names,
    queues,
    task_queues,
)
from api.infrastructure.settings import Settings


@pytest.mark.parametrize(
    "event,lane",
    [
        ("dialogue.respond", "dialogue"),
        ("dialogue.recover", "dialogue"),
        ("notifications.email", "notifications"),
        ("notifications.offer_issued", "notifications"),
        ("commerce.receipt.remind_first", "notifications"),
        ("catalog.project", "search"),
        ("commerce.release.execute", "critical"),
        ("commerce.refund.execute", "critical"),
        ("commerce.payout.recover", "critical"),
        ("commerce.dispute.escalate", "critical"),
        ("conversations.handback", "critical"),
        ("unknown.event", "critical"),
    ],
)
def test_event_lanes_keep_slow_work_out_of_critical_capacity(event, lane):
    assert event_lane(event) == lane


def test_configurable_lane_names_have_durable_native_dead_letter_routes():
    settings = Settings(
        _env_file=None,
        TASK_QUEUE="test.jobs",
        DIALOGUE_QUEUE_SUFFIX="models",
        NOTIFICATION_QUEUE_SUFFIX="mail",
        SEARCH_QUEUE_SUFFIX="index",
    )
    assert queue_names(settings) == {
        "critical": "test.jobs",
        "dialogue": "test.jobs.models",
        "notifications": "test.jobs.mail",
        "search": "test.jobs.index",
    }
    assert len(task_queues(settings)) == 4
    for lane in queue_names(settings):
        queue, dead = queues(settings, lane)
        assert queue.durable and dead.durable
        assert queue.routing_key == queue.name
        assert queue.queue_arguments["x-dead-letter-routing-key"] == dead.name


@pytest.mark.parametrize(
    "changes",
    [
        {"DIALOGUE_QUEUE_SUFFIX": "notifications"},
        {"SEARCH_QUEUE_SUFFIX": ""},
        {"TASK_QUEUE": "same", "DEAD_LETTER_QUEUE": "same"},
        {"TASK_QUEUE": "q" * 250},
        {"DIALOGUE_QUEUE_SUFFIX": "bad/name"},
    ],
)
def test_ambiguous_or_invalid_queue_configuration_fails(changes):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **changes)

from uuid import uuid4
import pytest
from api.infrastructure.jobs.service import envelope, ExecutionPolicy


@pytest.mark.parametrize(
    "refs",
    [
        {"private_price": "5000"},
        {"chat_body": "private message"},
        {"token": "private-secret"},
        {"nested": {"user_id": str(uuid4())}},
    ],
)
def test_private_payloads_cannot_be_broker_event_references(refs):
    with pytest.raises((ValueError, TypeError)):
        envelope("test.event", refs)


def test_backoff_is_bounded_even_for_large_failure_counts():
    policy = ExecutionPolicy(retry_base_seconds=2, retry_max_seconds=60)
    assert policy.backoff(1).total_seconds() == 2
    assert policy.backoff(100000).total_seconds() == 60


def test_invalid_execution_limits_rejected():
    with pytest.raises(ValueError):
        ExecutionPolicy(max_handler_attempts=0)


def test_naive_execution_timestamps_are_rejected():
    from datetime import datetime
    from api.infrastructure.jobs.service import instant

    with pytest.raises(ValueError):
        instant(datetime(2030, 1, 1))

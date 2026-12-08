"""Idle backoff reduces reads without dropping a lane or retrying money operations."""

import pytest

from api.infrastructure.jobs import publication


@pytest.mark.parametrize(
    "results,expected,ceilings",
    [
        ([0, 0, 0, 0, 0], [2, 4, 8, 10, 10], {}),
        ([0, 0, 1, 0], [2, 4, 1, 2], {}),
        ([RuntimeError(), 0, 1], [2, 4, 1], {}),
        ([0, 0, 1, 0], [2, 2, 1, 2], {"critical": 2}),
    ],
)
def test_idle_lane_caps_resets_on_work_and_backs_off_failure(
    monkeypatch, results, expected, ceilings
):
    waits = []
    values = iter(results)

    class Stop:
        def is_set(self):
            return len(waits) >= len(expected)

        def wait(self, delay):
            waits.append(delay)

    def publish(*args, **kwargs):
        result = next(values)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(publication, "publish_due", publish)
    lanes = publication.LanePublishers(
        None, None, poll_seconds=1, idle_poll_seconds=10, idle_poll_by_lane=ceilings
    )
    lanes.stopped = Stop()
    lanes.run("critical")
    assert waits == expected


def test_idle_backoff_is_opt_in_for_existing_callers():
    lanes = publication.LanePublishers(None, None, poll_seconds=0.01)
    assert lanes.idle_poll_seconds == 0.01

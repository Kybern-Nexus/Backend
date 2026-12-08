"""Independent bounded outbox loops; each transaction owns its SQLAlchemy session."""

import logging
import math
import threading
import time

from .routing import LANES
from .service import publish_due


class LanePublishers:
    def __init__(
        self,
        factory,
        publisher,
        *,
        batch_size=25,
        poll_seconds=1,
        idle_poll_seconds=None,
        idle_poll_by_lane=None,
        policy=None,
        progress=None,
    ):
        if (
            type(batch_size) is not int
            or not 1 <= batch_size <= 250
            or not math.isfinite(poll_seconds)
            or not 0 < poll_seconds <= 60
        ):
            raise ValueError("Invalid lane publication limits")
        if idle_poll_seconds is not None and (
            not math.isfinite(idle_poll_seconds) or not 0 < idle_poll_seconds <= 60
        ):
            raise ValueError("Invalid idle publication interval")
        self.idle_poll_seconds = max(poll_seconds, idle_poll_seconds or poll_seconds)
        if not math.isfinite(self.idle_poll_seconds) or self.idle_poll_seconds > 60:
            raise ValueError("Invalid idle publication interval")
        self.idle_poll_by_lane = idle_poll_by_lane or {}
        if any(
            lane not in LANES or not math.isfinite(delay) or not 0 < delay <= 60
            for lane, delay in self.idle_poll_by_lane.items()
        ):
            raise ValueError("Invalid per-lane idle interval")
        self.factory, self.publisher = factory, publisher
        self.batch_size, self.poll_seconds, self.policy = (
            batch_size,
            poll_seconds,
            policy,
        )
        self.progress = progress or (lambda lane: None)
        self.stopped = threading.Event()
        self.threads = []

    def start(self):
        if self.threads:
            raise RuntimeError("Lane publishers already started")
        for lane in LANES:
            thread = threading.Thread(
                target=self.run, args=(lane,), name="outbox-" + lane, daemon=True
            )
            self.threads.append(thread)
            thread.start()
        return self

    def run(self, lane):
        ceiling = max(
            self.poll_seconds, self.idle_poll_by_lane.get(lane, self.idle_poll_seconds)
        )
        delay = self.poll_seconds
        while not self.stopped.is_set():
            count = 0
            try:
                count = publish_due(
                    self.factory,
                    self.publisher,
                    limit=self.batch_size,
                    policy=self.policy,
                    lane=lane,
                    should_stop=self.stopped.is_set,
                    on_progress=lambda: self.progress(lane),
                )
                self.progress(lane)
            except Exception as error:  # noqa: BLE001 - keep the isolated lane retrying; never log exception bodies
                logging.getLogger(__name__).error(
                    "Outbox lane %s failed: %s", lane, type(error).__name__
                )
            delay = self.poll_seconds if count else min(ceiling, delay * 2)
            self.stopped.wait(delay)

    def close(self, timeout=20):
        self.stopped.set()
        deadline = time.monotonic() + timeout
        for thread in self.threads:
            thread.join(max(0, deadline - time.monotonic()))
        return all(not thread.is_alive() for thread in self.threads)

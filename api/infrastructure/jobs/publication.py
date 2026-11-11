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
        while not self.stopped.is_set():
            try:
                publish_due(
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
            self.stopped.wait(self.poll_seconds)

    def close(self, timeout=20):
        self.stopped.set()
        deadline = time.monotonic() + timeout
        for thread in self.threads:
            thread.join(max(0, deadline - time.monotonic()))
        return all(not thread.is_alive() for thread in self.threads)

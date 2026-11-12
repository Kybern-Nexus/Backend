# R-02 controlled consumer backpressure — 2026-11-12

Real PostgreSQL and RabbitMQ, two separate solo Celery workers, isolated
`backend_verify` and random verification queues. No provider calls or production
resources. A transaction locks only the owned notification head event. Six
successive bursts target half-second intervals, each adding ten notifications
and a critical health job. Every critical job completes while the notification
consumer remains blocked and the ready backlog grows. Publication uses confirmed
messages for fixture-owned IDs only; unrelated pending outbox work is untouched.

Observed: 61 notification jobs including the blocked head, six critical jobs and
one excluded warmup. The burst phase took 3.429 seconds, notification-ready peak
was 60, observed critical completion was 0.221–0.276 seconds (200ms completion
polling), and drain after lock release took 2.723 seconds. All 68 events completed
with exactly one receipt and one handler execution. Raw aggregate results are in
the adjacent JSON. Fixture teardown stops owned workers, deletes owned events and
receipts, then removes the unique queues even if the test fails.

This is a controlled consumer-stall/recovery test. It does **not** establish
steady-state service capacity, dispatcher throughput, RabbitMQ-server saturation,
managed-service failover, or production latency SLOs. Burst timing is observed,
not an assertion of fixed-rate arrivals. Production workload targets, hardware,
provider and independent operations acceptance remain open under R-01/DEC-07.

Reproduce through `scripts/run_local_broker_verification.py`, which includes this
broker test alongside existing worker/recovery tests. Run sequentially against
the isolated verification services. Optionally set `QUEUE_BACKPRESSURE_REPORT` to
an output path to capture aggregate timings; no credentials, payloads or business
identifiers are included. This test deliberately does not add delay hooks to
application worker code.

Validation: the new scenario and complete `test_broker_delivery.py` module
passed together: **14 passed in 85.14 seconds**. Ruff, format, tracker, coverage,
source-hash and whitespace checks passed. No application runtime code changed.

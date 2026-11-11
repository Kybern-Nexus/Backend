# R-02 independent outbox publication

## Change

The earlier dispatcher consumed one oldest-first batch across all event types. Independent worker queues did not prevent an older notification backlog from taking publication slots, or one slow confirm from delaying the next critical batch.

The dispatcher now runs five independent bounded publication loops (four task lanes plus direct dead-letter publication) in the same process. Each selects only its lane's due records, preserving oldest/event-ID order, `SKIP LOCKED`, one transaction per attempt, publisher confirms, retry limits and durable deduplication. Routing and SQL partitioning share a provider-neutral policy. `OUTBOX_LANE_BATCH_SIZE` defaults to 25; namespace/provider configuration and worker queues are unchanged. No database schema migration is required.

One lane's broker-confirm wait no longer blocks another lane's next batch. Every publisher has its own heartbeat; dispatcher health checks require fresh maintenance and all five lane heartbeats. Failures log only the fixed lane and exception class. Shutdown stops between attempts and waits a bounded shared grace; ambiguous broker acceptance still relies on the existing crash/redelivery/inbox protocol.

See `docs/operations/worker-queues.md` for settings and operational limits. Threads share database/broker infrastructure; this is not resource reservation at those services or a guarantee against arbitrarily large query costs. Per-lane backlog/age metrics, representative saturation, managed services and production SLO acceptance remain open.

## Evidence

The focused real-PostgreSQL configuration/durable/routing suite passed **73 tests in 3.03 seconds**:

- SQL lane filters match broker routing and do not overlap, including near-prefix cases that would be misclassified if underscores were treated as SQL wildcards.
- Forty older notification events do not consume a critical publication slot; the final regression also applies the same check to a dead-letter backlog. Oldest-first notification order is retained within its lane.
- A blocked notification confirmation does not stop a later critical batch from publishing.
- Invalid lanes and stopped loops do not open a session; stale/missing lane heartbeats fail dispatcher health.

The real RabbitMQ extension holds a notification publication, requires a critical worker to consume the first event and a second event inserted while notification publication is still blocked, then permits notification publication. No live provider is invoked. An additional process test starts the actual dispatcher, requires delivery and all-lane heartbeat health, and verifies clean SIGTERM shutdown.

Reproduce the complete isolated backend/broker suite with:

```sh
.venv/bin/python scripts/run_local_broker_verification.py
```

Use the dedicated local verification database/Redis/vhost and do not run another database suite concurrently. Queue/fixture cleanup is owned and explicit. Compose remains inside the existing resource cap; new threads do not add services or port bindings. The default worker lanes and environment suffix overrides remain intact.

## Final regression

The broad backend/broker suite passed **1,338 tests in 361.59 seconds** before the additional process-lifecycle case and dedicated dead-letter publication refinement. The final affected suite then passed **101 tests in 90.57 seconds**, covering outbox fairness, all broker delivery cases, real notification delivery through Mailpit, durable jobs, settings, routing and Compose. The final Compose-only check also passed all nine tests after adding the dispatcher shutdown-grace setting.

Both a notification backlog and a direct dead-letter publication backlog now have independent capacity from critical publication. The direct dead-letter loop targets the existing configured DLQ and adds no worker queue/service. The real process test verified actual critical delivery, maintenance and all five lane heartbeats, successful `--health`, and exit code zero on SIGTERM. No live financial/model/email provider was activated.

The final affected modules were `verification/test_outbox_fairness.py`, `verification/test_broker_delivery.py`, `verification/test_notification_broker.py`, `verification/test_durable_jobs.py`, `verification/test_settings.py`, `verification/test_job_routing.py` and `verification/test_compose.py`, using the dedicated local verification vhost, unique `verify.*` queue names and existing isolation/opt-in flags. No production namespace was touched.

Source snapshot: `r-02-outbox-fairness-source-2026-11-11.json`, based on Backend `bc09797`. Compose all-profile expansion, new-module Ruff/import/format checks, source-hash, tracker, release-map and whitespace validation passed. Existing services, ports, volumes and memory budget are retained. R-02 remains in progress for per-lane backlog/age observability, representative large-data/saturation/SLO qualification and managed/provider/operational acceptance.

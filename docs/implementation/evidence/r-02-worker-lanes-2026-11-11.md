# R-02 independent job execution lanes

Implemented configurable critical, dialogue, notification and search queues with separate Compose worker processes. See `docs/operations/worker-queues.md` for routing, settings, explicit subscriptions and rolling/draining instructions. Existing database-backed job execution and dead-letter semantics remain in place.

New real RabbitMQ coverage blocks a notification worker on an owned synthetic event row, proves a critical worker completes its event while that lock is still blocking notifications, then releases the lock and requires notification completion. Both workers use separate subscriptions and hostnames. Ordinary broker fixtures subscribe to all lanes and delete every uniquely namespaced task queue during cleanup. The synthetic notification references a nonexistent delivery, so no live message is sent.

Configuration checks exercise event-class routing, custom suffixes, durable native dead-letter routes and rejection of collisions/oversized names. Compose tests preserve ports, volumes, bounded logs and the existing total memory guard. A custom expanded-configuration check verifies suffix overrides reach every relevant process and worker subscription.

## Development resource budget

The first candidate exceeded the existing 6 GiB service-cap contract; that failure was retained and the contract was not weakened. Three new lane workers receive 256 MiB each; the critical worker retains 384 MiB. Development-only caps were rebalanced within the same total, based on observed existing container usage:

| Service | Before MiB | After MiB |
| --- | --- | --- |
| Elasticsearch | 1536 | 1408 |
| RabbitMQ | 384 | 256 |
| Redis | 192 | 128 |
| Mailpit | 128 | 64 |
| Prometheus | 256 | 128 |
| Tempo | 512 | 384 |
| Loki | 256 | 192 |
| Collector | 256 | 192 |

API, migrations, frontend, database, indexer and critical worker limits are preserved. Total declared service caps remain **6144 MiB**, leaving the existing nominal 2 GiB host/dev-tool headroom on an 8 GiB lab. This is a development allocation, not production sizing or proof that all new caps have been exercised in containers. The real broker test runs owned Celery processes; Compose syntax/custom wiring and resource contracts are checked separately. Monitor OOM/restarts when deploying the updated local stack.

## Validation scope

Focused configuration/durable-job checks: 61 passed in 2.51 seconds. Final Compose contract checks: 9 passed in 0.14 seconds. All-profile Compose expansion passes; app-only expansion still requires its existing dependency profiles. Custom queue overrides are wired consistently and every existing service port mapping is unchanged. Broader broker/application regression results follow below.

R-02 stays in progress. These lanes do not establish sustained publisher fairness, saturation, shared-database isolation, agreed production SLOs, managed failover or financial-provider acceptance.

## Final regression result

The broad candidate run completed with **1,319 passed and one failed in 379.46 seconds**. The sole failure was the Compose service-cap guard, before the development memory rebalance above; it was not suppressed or weakened. The final Compose suite passed all nine checks after correction.

After the final topology/fixture/configuration changes, the affected isolated suite passed **86 tests in 69.71 seconds**: settings, routing, durable jobs, real broker delivery, real notification delivery and Compose contracts. This includes four real confirmed-publisher cases requiring a task to appear only in its intended lane with the original ID-only payload; the blocked-notification/critical-progress test; offline delivery, duplicates, in-flight worker death, interrupted publish commit and native/application dead-letter handling. The notification delivery tests use local Mailpit. No real model/email/payment provider was activated.

The final affected modules were `verification/test_settings.py`, `verification/test_job_routing.py`, `verification/test_durable_jobs.py`, `verification/test_broker_delivery.py`, `verification/test_notification_broker.py` and `verification/test_compose.py`, invoked with the existing isolated environment, opt-in broker/integration flags, dedicated local verification vhost and unique `verify.*` queue namespace. The complete suite can be reproduced with `.venv/bin/python scripts/run_local_broker_verification.py`; a second entire full-suite run was not substituted for the focused final checks.

Source snapshot: `r-02-worker-lanes-source-2026-11-11.json`, based on Backend `e5800a1`. Compose expansion with custom base/suffix settings, source-hash, focused Ruff/import checks, tracker, release-map and whitespace checks passed. The architecture document and runbook now describe the implemented lanes and explicit remaining capacity/fairness gates.

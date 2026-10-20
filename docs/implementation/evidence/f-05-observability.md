# F-05 — OpenTelemetry and diagnostics foundation

Recorded 2026-10-20 UTC. Owner: Codex (engineering implementer).
Backend base `7fb42bcdf4615d28ef47a76742b0f3f3c21ae0e1` plus uncommitted foundation
work; exact source manifest: `f-05-source-snapshot.json`. No push or production
deployment. Python 3.14.8, OpenTelemetry API/SDK/HTTP exporters 1.45.1,
PostgreSQL 16.15, RabbitMQ 4.1.6, Celery 5.6.3.

## Acceptance results

1. **Passed — synthetic API/outbox/broker/worker with safe correlated logs.**
   A private in-process FastAPI command runs the production ASGI diagnostic
   middleware, commits a real isolated PostgreSQL outbox row with validated W3C
   context, publishes with real RabbitMQ confirms and executes in a real subprocess
   Celery worker. The live smoke queries Tempo and asserts parentage
   `http.request → outbox.publish → work.consume`, queries trace-correlated logs
   from Loki, and queries completed worker metrics from Prometheus. It injects
   synthetic cookie/authorization/query/path canaries and checks their absence
   from returned diagnostic exports. No public synthetic route was added.
2. **Passed — bounded metrics and sensitive-field filtering.**
   SDK tests verify private exception/header/query/extra-field canaries do not
   appear in spans, logs or metrics. Two hundred unique user/order label inputs
   retain one series per operation/outcome; SDK views also restrict attributes.
   Unmatched routes/methods normalize to bounded values. Trace/log queues are
   bounded; a stalled exporter with 1,000 spans does not block commands and drops
   overflow. SDK processor/exporter metrics use the application meter provider.
   A replica test verifies distinct opaque infrastructure instance IDs so replicas
   do not overwrite each other's cumulative counters. Broken stdout does not print
   Python logging's original-message fallback. Collector independently restricts
   attributes; local application stdout buffers/storage are bounded/nonblocking.
3. **Passed — Collector/export failure preserves business/audit durability.**
   The live smoke stops the actual development Collector, completes another
   command through PostgreSQL/RabbitMQ/worker, forces failed SDK network exports,
   verifies the committed receipt and restores the Collector in cleanup. A separate
   real PostgreSQL test forces failed trace exports while quarantining a command,
   atomically recording audited replay, and committing a domain update plus receipt
   exactly once. Durable state remains independent of sampled diagnostic delivery.

Only `system.health` exists as an operational handler. These checks do not claim
that checkout, PricePal, ledger, payments, browser consent, or all workflow audits
already exist. Frontend server/browser and feature instrumentation remain E-06/E-07
work. All release gates remain pending.

## Commands and observed results

- `.venv/bin/python scripts/run_local_broker_verification.py`: **85 passed in
  13.93 seconds**, no skips, final run. Uses `backend_verify`, dedicated
  `martsplaza_verify` vhost, random queues, real subprocess workers and provider
  HTTP/email tripwires. Includes two added real-DB trace/durability checks, six
  SDK checks and four safe request/logging checks.
- `.venv/bin/python scripts/verify_local_observability.py --collector-outage`:
  **both PASS outputs**, with actual Tempo/Loki/Prometheus queries and stopped
  Collector. It removes its own synthetic rows/queues and restores the Collector.
- Isolated Alembic: `upgrade head`, `downgrade c42d7e108fa3`, `upgrade head`:
  **passed**. Nullable context columns on outbox/deadlines; head **d53e8f2190b4**.
  Normal development DB was migrated by the Compose migration job and confirmed at
  this head. Apply additive schema before app rollout; roll back app code before
  dropping columns. No application database or volume was removed.
- `docker exec backend-collector-1 /otelcol-contrib validate --config=/etc/otelcol-contrib/config.yaml`:
  **passed**, final invocation bounded with `timeout 30`.
- `docker cp ops/observability/rules.test.yaml backend-prometheus-1:/tmp/martsplaza-rules.test.yaml`;
  `docker exec backend-prometheus-1 promtool test rules /tmp/martsplaza-rules.test.yaml`:
  **SUCCESS**. Sustained Collector/backlog/dead-job alerts and API error alert
  with sufficient traffic pass; low traffic does not trigger the API ratio alert.
- Authenticated Grafana API read of UID `martsplaza-foundation`: **passed**, six
  provisioned panels. Generated local admin credentials stayed private. Development
  Alertmanager has a sink receiver; no human email/WhatsApp/page was sent or tested.
- Actual Prometheus queries for `martsplaza_outbox_oldest_due_seconds`,
  `martsplaza_outbox_records`, `martsplaza_operation_duration_seconds_count`:
  **passed**, nonempty series from the running stack.
- Final actual Compose API-image operational command → dispatcher → worker:
  **passed**, one committed receipt/handler attempt. This exercises the normal dev
  broker/queue independently of the test vhost. No payment/email operation occurs.
- SHA-256 comparison of final container `main.py`, settings, diagnostic/telemetry,
  worker, job service/broker/pump against working source: **passed**.
- `UV_CACHE_DIR=/tmp/martsplaza-uv-cache uv pip check --python .venv/bin/python`:
  **100 packages checked, compatible**. Hashed runtime/development locks regenerated
  and synchronized. This is dependency consistency, not a fresh vulnerability audit.
- Selected Ruff `F401,F821`, `git diff --check`, tracker validation: **passed**.
  Frontend code was unchanged; no new frontend build/test claim is made here.

## Local image, capacity and recovery limits

A full canonical `Dockerfile` build with new hashed dependencies passed using the
cloud CA BuildKit secret. Final source-only refreshes validated pinned installed
versions; the VFS-only local image was repacked to fit the workspace. Final
API/worker/dispatcher image:
`sha256:ea3a9d4450de949b846f23d6e19e921033d47e9beadc3c44084dca90e3059e3e`.
This disposable local repack is not production supply-chain/provenance evidence.
The tracked canonical Dockerfile remains the production build path.

An initial restore exhausted the 32-GiB VFS filesystem after a cache-cleanup
command lacked the writable buildx directory. The sandbox could not start until
new task containers/cache were removed. All volumes were preserved. Repacking
only the local backend image reclaimed space and the complete stack was restored.
Collector validation also hit pressure with 128 MiB; its limit is now 256 MiB and
its memory limiter is 192 MiB plus a 32-MiB spike allowance. Final Collector
validation and all readiness probes passed. Caps total **5664 MiB**, including
exited migration. No new full-stack load/startup benchmark is claimed. The
workspace has historical OOM events and remains a constrained development host;
this is not evidence of production failure-capacity clearance.

All 15 development services were running at final capture (`f-05-services.txt`),
with instrumented API/worker/dispatcher, search and observability readiness healthy.
The exited migration container was removed after success to save VFS space.
PostgreSQL/Redis volumes, loopback port bindings and administrative authentication
were retained. Runbooks/configuration: `docs/implementation/observability.md`.

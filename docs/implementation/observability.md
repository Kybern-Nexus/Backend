# Diagnostics foundation and operator runbook

F-05 implements backend HTTP, outbox publication and durable work attempts with
OpenTelemetry API/SDK/OTLP HTTP exporters **1.45.1**. Instrumentation scope is
`martsplaza.foundation/1.0`. These are diagnostics, not accounting or audit records.
Only the operational health handler exists today; feature tasks must add their
own reviewed spans, product events and protected domain audits. Next.js server,
browser performance/consent and complete workflow instrumentation remain E-06/E-07
acceptance work. No browser collector token or public ingestion endpoint is added.

## Configuration

| Setting | Default / meaning |
| --- | --- |
| `TELEMETRY_ENABLED` | false outside Compose; explicit opt-in |
| `OTEL_SERVICE_NAME` | API, worker or dispatcher role |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://localhost:4318`, base for HTTP/protobuf `/v1/{traces,logs,metrics}` |
| `OTEL_EXPORTER_OTLP_HEADERS` | Server-only comma-separated `key=value` authentication headers; never browser configuration |
| `OTEL_EXPORTER_OTLP_CERTIFICATE` | Optional custom CA file, otherwise service/system trust |
| `OTEL_EXPORT_TIMEOUT_SECONDS` | 2; range `(0,10]` seconds per exporter budget |
| `OTEL_EXPORT_QUEUE_SIZE` | 256 per trace/log queue; range 16–4096 |
| `OTEL_TRACE_SAMPLE_RATIO` | 0.1 root sampling; Compose uses 1.0 for reproducible development |
| `OTEL_METRIC_INTERVAL_SECONDS` | 15; range 5–300 |
| `SERVICE_VERSION` | `development`; bounded release identifier |

Compose maps matching `MP_OTEL_*` settings, `MP_TELEMETRY_ENABLED` and
`MP_SERVICE_VERSION`; see `.env.compose.example`. Endpoints/headers/CA change through
configuration. OTLP HTTP/protobuf is the supported transport; this does not claim
that arbitrary vendor protocols or gRPC settings work. Production rejects plain
HTTP when telemetry is enabled. CA verification stays enabled. Mount configured CA
files read-only and inject credentials through deployment secrets. Each process has a generated opaque `service.instance.id`, preventing counters
from different replicas from overwriting each other. This infrastructure identity
is not a user/store metric label. No arbitrary
resource attributes or baggage are forwarded from the environment or browser.

The optional observability profile must be started to collect signals locally;
its absence can lose diagnostics but does not stop requests/work. Each SDK
trace/log queue drops on overflow. Export is asynchronous, batches are at most
64 records, and transport retries are bounded by the configured timeout. SDK
internal processor/export metrics are enabled with the same meter provider;
queue capacity/size, processed/dropped and exporter errors become observable once
the metrics path works. A complete monitoring outage can also hide these metrics:
use independent external health checks in production, not a claim that a stopped
Collector can report its own failure. Shutdown drains are bounded by SDK/exporter
budgets; this is not an absolute hard real-time shutdown guarantee.

Collector batches are capped at 256 records. Tempo/Loki export queues cap at 64
batches and two consumers per exporter with at most 30 seconds of retry. The Collector has a 256-MiB container budget and a 192-MiB memory limiter
with a 32-MiB spike limit. Processor
memory limiting precedes the attribute allowlist and batching. These queues are
intentionally lossy diagnostics, not durable business queues. Local retention
remains 24 hours for logs/traces. Production retention/SLOs/on-call destinations
and capacity remain release decisions, not approved by these development defaults.

## Correlation and privacy

The HTTP ASGI boundary generates request IDs, returns `X-Request-ID`, starts a
server trace, and records only a matched route template, normalized method,
status and elapsed seconds. Unknown paths become `unmatched`; query strings,
headers and bodies are never telemetry attributes. Untrusted incoming trace or
request IDs do not identify a user or choose the API's trace. Instrumentation
preserves streaming, exception propagation and request context cleanup.

Enqueue persists only validated W3C `traceparent` (nullable `VARCHAR(55)`) beside
outbox/deadline state in the caller's transaction. No baggage, tracestate, claims,
chat content, price minimums or provider payloads are stored in diagnostic context.
Publication starts a producer attempt and adds its context to the Celery message
header. Consumption recovers the original context from PostgreSQL and accepts a
broker parent only within that persisted trace; an unrelated header is ignored.
Re-publication/replay retain logical event IDs and the durable original context.
Future long-lived workflows should start linked traces rather than retaining a
single active span for days. No database SQL/bindings or generic provider bodies
are automatically captured.

All root diagnostic output uses allowlisted JSON fields; arbitrary log messages,
exception values and stack text are omitted. Uvicorn access logging is disabled,
and its error handler uses this boundary. The safe OTLP handler receives only
approved event names and the formatted allowlist, never raw Python log records.
Request/job logs carry trace/span IDs and opaque event/request IDs. Unknown legacy
messages are classified as `diagnostic.unclassified` on stdout and are not exported
as arbitrary message bodies. This deliberately reduces legacy troubleshooting
context; replace important legacy messages with reviewed structured events as
features migrate. Do not re-enable raw messages to diagnose an incident.

The Collector applies an independent resource/attribute allowlist. Its endpoint is
private development infrastructure; its attribute filter does not sanitize an
arbitrary caller's log body and is not a public ingestion security boundary.
Protect managed ingestion with network/TLS/auth controls. Diagnostic exports are
not a substitute for permission-checked, transactional domain/audit writes.
The old file called `audit.log` was ordinary logging and has been removed; durable
work replay audit records remain PostgreSQL rows independently of telemetry.

## Metrics and dashboards

`martsplaza.operations` counts attempts (not logical sales), and
`martsplaza.operation.duration` records seconds through response streaming or work
completion. Labels: finite operation/outcome; API route template, normalized
method and status class. IDs, exception text and other dimensions are dropped.
The SDK metric view also restricts attributes. `completed` on HTTP means a
non-5xx response, not a paid order or successful business action.

Prometheus exports `martsplaza_operations_total` and
`martsplaza_operation_duration_seconds_*`. The dispatcher refreshes
`martsplaza_outbox_records{outcome="pending|published|dead"}` and
`martsplaza_outbox_oldest_due_seconds` every metric interval. Age measures eligible
pending/published work against `available_at`; future intentional delays are
excluded. It is not source-commit age or partner processing latency. Quarantined
counts are operational records and need operator review. Missing observations are
alerted separately from zero backlog. No transaction commits depend on metrics.

Grafana provisions dashboard UID `martsplaza-foundation`, in folder MartsPlaza,
with API rate/p95, worker rate, outbox age/states and Collector scrape health.
Loki/Tempo datasource correlation is provisioned. Administrative access remains
authenticated and loopback-only. Production tenant permissions require separate
review; merchants must never receive platform-wide diagnostic access.

## Collector unavailable

Impact: traces/logs/metrics may be missing; durable domain work must keep running.
Check `observability-health`, Collector startup errors, exporter queue/error
metrics and the application dashboard. Verify configured protocol, CA/auth and
network before retrying. Restore the Collector/backend and confirm a new synthetic
trace arrives. Dropped diagnostics cannot be reconstructed as full traces.
`CollectorMetricsUnavailable` waits two minutes; it depends on Prometheus still
being alive. Keep the independent external monitoring path for production.

## API errors

`APIErrorRateElevated` requires over 5% failed attempts, at least 20 requests in
five minutes, sustained for five minutes. These are development warning thresholds,
not an approved SLO or low-volume synthetic replacement. Check route-level
latency/status, safe trace correlation and database/broker health. Never copy
cookies, bank details or private chat into an incident report.

## Delayed work

`OutboxProcessingDelayed` waits for eligible age over 60 seconds for two minutes.
`DispatcherTelemetryMissing` waits for missing observations across five minutes,
then two more minutes. Check dispatcher heartbeat, PostgreSQL connectivity, RabbitMQ
publisher confirms, queue depth and worker liveness; inspect row status/attempts
with the durable execution runbook. Restore the failed dependency before replay.
Do not infer that one merchant's intentionally deferred obligation is an on-call
incident solely from its business deadline.

## Quarantined work

`DurableWorkQuarantined` fires after dead rows persist for five minutes. Inspect
safe failure classes and event references with the operator CLI. Fix the cause,
then follow the audited dry-run/replay procedure in `durable-execution.md`.
Never blindly replay provider transfers or treat a timeout as a failed payment.
No alert sends email/WhatsApp or pages a person: Alertmanager currently routes to
its development-only sink. Production owners, destinations and escalation are
release setup requirements.

## Verification

Run the isolated broker suite first (it prepares the dedicated verification vhost):

```sh
.venv/bin/python scripts/run_local_broker_verification.py
.venv/bin/python scripts/verify_local_observability.py --collector-outage
```

The smoke creates a private in-process synthetic API, real PostgreSQL outbox row,
confirmed RabbitMQ publication and real subprocess worker, then verifies the
three spans in Tempo, trace-correlated logs in Loki and work metrics in Prometheus.
It injects only test canaries, uses random dedicated queues, removes its own rows
and queues, and restores the Collector in `finally`. It adds no production route.
The outage option briefly stops `backend-collector-1`; use only this local stack.
Durable replay audit during exporter failure is separately verified by real
PostgreSQL tests. In-memory tests force an exporter stall and queue overflow,
check private canaries across all three SDK signals, and check bounded cardinality.

Validate Collector configuration and Prometheus rules using their pinned tools:

```sh
docker exec backend-collector-1 /otelcol-contrib validate --config=/etc/otelcol-contrib/config.yaml
docker cp ops/observability/rules.test.yaml backend-prometheus-1:/tmp/martsplaza-rules.test.yaml
docker exec backend-prometheus-1 promtool test rules /tmp/martsplaza-rules.test.yaml
```

Do not mark feature telemetry, load testing, production alert delivery, privacy
consent, immutable financial audits, or launch readiness complete from these
foundation checks. Their workflow/release tasks remain open.

The application stream handler also suppresses Python logging's raw-message
fallback when stdout fails. A broken sink drops diagnostics without printing the
original private message to stderr. Development API/worker/dispatcher Docker log
drivers use a bounded 1-MiB nonblocking buffer and rotate three 10-MiB files each.
Production must configure an equivalent bounded, nonblocking collection path;
SDK queue bounds alone do not bound an orchestrator's stdout storage.

# P-02 live configuration, grounded listing answers and usage controls — 2026-10-21

P-02 remains **in progress**. This follows the pushed Backend `953f52c` and Frontend
`f2f474b` checkpoint. Live model quality is unverified because no key is configured.
The native adapter path is exercised with mock HTTP; that is not a live-provider
success claim. See [operations](../../pricepal/model-operations.md) and
[source hashes](p-02-usage-source-snapshot.json).

## Behaviour

Gemini 3.1 Flash-Lite is selected. Development configuration enables eligible
conversation processing once the operator supplies the server-only key. Missing
keys select the disabled adapter, report the assistant unavailable and queue no
model turns; ordinary buyer messages and API startup remain available. The base
chat switch remains off unless explicitly configured. Existing ignored Compose
values override defaults; the operations guide lists the three required variables.
No key or private environment file is committed.

Fixed the live composition-root timeout being passed to the budget constructor
instead of Gemini. A configured native-adapter worker test now verifies request
timeout, durable reply and snapshotted token/rate accounting together.

Admission serializes global daily call/cost reservations, a global minute limit,
per-buyer/store minute limits and concurrent calls across workers. Defaults are
100 calls/day, $1/day reserved, 10 calls/minute globally, six per buyer/minute,
30 per store/minute and four concurrent calls. Five unavailable calls admitted
inside a rolling 60-second window pause that provider/model until the window
count falls. Existing dedupe/replay works even while the circuit is open.
Unknown outcomes retain their budget reservation and cannot trigger a second call.

Per-invocation rates preserve historical estimates when configuration changes.
Reported output plus thinking tokens use the output rate; missing usage/rates
remain unknown. Aggregate reports, ten telemetry gauges, a Grafana dashboard and
five Prometheus alerts distinguish reservations, estimates, unknowns, active calls,
expired calls and queued work. The optional operator-supplied invoice comparison
is diagnostic, not automated proof of reconciliation.

The dispatcher redacts completed result payloads after a configurable 90 days in
bounded batches, skipping queued turns and unresolved calls. Accounting/dedupe
rows remain so old messages cannot bill again. This is not complete account-data
erasure or a final financial-retention policy.

The model can select an exact excerpt from a bounded public product description.
The server checks it against the current listing before accepting and replying.
The reply attributes it to the listing. No free-form model prose or invented
product claim becomes a commitment; product questions issue no offer/agreement.
The corpus now has 22 offline cases and 19 eligible live language cases (three
faulty extraction fixtures are offline-only). Live runs are explicit, sequential,
no-retry and capped at a $0.10/configured-budget pessimistic run reservation.

## Validation

- Full isolated backend/broker suite: **441 passed (49.65s)**.
- Real browser suite: **13 passed (1.3m)**, using the existing production frontend
  build and current isolated HTTP backend. No frontend code changed in this increment.
- Reversible scratch migration: empty -> head -> P-03 head -> head passed,
  including rate fields and lookup/retention indexes. Scratch database removed.
- Synthetic aggregate usage was exported through the real local OTLP collector.
  All ten Prometheus metric names were checked; the circuit gauge is exported
  with the `_ratio` suffix, which the alert/dashboard queries now use.
- Promtool: 10 rules valid; alert unit scenarios passed for firing, non-firing and
  missing telemetry cases.
- Offline corpus: **22/22 passed**; selected Ruff F, whitespace and tracker checks. Development Compose configuration
  validates with app/search/observability profiles; configured host ports remain unchanged.
- Live evaluator with missing key exits before transport creation; low run budget
  is separately tested to fail before client creation. No live requests/charges.

## Remaining

Run the live corpus with the user's local key and investigate compatibility,
relevance, ambiguity and language quality before production use. General store
FAQ, confirmed preference suggestions and richer natural phrasing remain beyond
the controlled replies/exact excerpts. Reconcile project invoices and agree final
accounting-tombstone/account-erasure policies. Alertmanager notification receivers
remain operator configuration; provisioned local rules do not notify people alone.

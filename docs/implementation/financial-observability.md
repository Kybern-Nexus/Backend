# Financial workflow diagnostics

The existing outbox dispatcher collects one read-only financial snapshot during
its existing metrics tick (`OTEL_METRIC_INTERVAL_SECONDS`, default 15 seconds).
There is no additional worker, cron job, API poller or production process. The
snapshot performs five fixed aggregate queries for payout work, release intents,
review cases, due verified-handover reviews and reminders awaiting E-05. It retrieves counts and minimum
timestamps, never rows of identities, bank data, beneficiary tokens, references,
amounts or provider response bodies. Counts are SQL aggregates, not a truncated
sample represented as a global total.

`FINANCE_METRICS_QUERY_TIMEOUT_MS` bounds each PostgreSQL statement (default 1000,
range 50–10000 milliseconds). Collection runs in a separate read-only transaction
and catches database failures without rolling back business work or preventing
the dispatcher heartbeat. On failure it clears work observations and exports
collection health zero, rather than reporting a false empty backlog. A monotonic
age gauge detects a stalled collector even if its exporter thread still runs.
The queries hold no business row locks. Query budgeting remains necessary as the
live dataset grows; diagnose timeout/query plans rather than disabling limits.

## Metrics and interpretation

| Prometheus series | Meaning |
| --- | --- |
| `martsplaza_finance_work_records` | Count for the finite `operation`/`outcome` bucket |
| `martsplaza_finance_oldest_seconds` | Oldest record age, or age past an expired lease/due review |
| `martsplaza_finance_collection_up` | Most recent collection succeeded (1) or failed (0) |
| `martsplaza_finance_collection_age_seconds` | Monotonic time since the last successful snapshot |
| `martsplaza_finance_collection_interval_seconds` | Configured collection interval, an unlabeled finite numeric value |

Operations are `payout`, `release`, `review` and `receipt`. Closed outcomes are
`queued`, `waiting_provider`, `uncertain`, `needs_review`, `restoration_pending`,
`expired_lease`, `financial_hold`, `due_review` and `awaiting_notifications`; only documented valid pairs
are exported. There are no user/store/item/provider labels. Buckets overlap:
an uncertain payout can also require review. Do not sum them into business totals,
money values or successful-transfer counts. Queued/waiting age starts at request
creation; uncertainty starts at submission; expired lease/review age starts at its
actual lease/deadline. These are operational signals, never release authority.

Dispatcher replicas observe the same global database work. The financial Grafana
dashboard and rules use `max by (operation, outcome)` rather than summing replicas.
Collector freshness uses the freshest replica; a healthy replica can continue
observing when another is down. Per-process liveness remains covered by the
existing infrastructure health checks. An empty adapter registry intentionally
produces `waiting_provider`; that state is visible but is not itself an alert.

Workflow spans/attempt durations cover receipt confirmation/review, payout
eligibility/reservation/claim/observation/dispatch, release assessment/preparation/
observation/dispatch/booking, financial case open/decision and statement matching.
`completed` means a function returned; it does not mean money moved, a release was
approved, a bank payout succeeded or a case was resolved. Arguments, return values
and SDK exception bodies are excluded from spans and metric labels.

## Diagnostics unavailable

Check the existing dispatcher, PostgreSQL reachability/migration revision,
configured statement budget and query plans. Failed collection exports no stale
healthy counts. Generic metrics/collector health can distinguish collection
failure from missing export. Restore diagnostics without changing payout state,
installing a fake adapter or treating missing data as zero obligations. The
freshness threshold is the larger of 60 seconds and three configured collection
intervals, using the freshest observed age across dispatcher replicas. A valid
300-second collection interval therefore gets a 900-second freshness budget. The
two/five-minute hold times and other rule thresholds are development
proposals, not accepted provider SLAs or production SLOs.

## Execution recovery

For overdue leases or submitted operations uncertain beyond 15 minutes, inspect
the owned durable intent, submission fence, recovery generation and next lookup
deadline using authorized operational access. Check the publisher/consumer and
accepted adapter's lookup health. A timeout, empty lookup or expired worker lease
is never permission to submit again. Preserve evidence and escrow/proceeds holds;
allow the existing fenced lookup/watchdog workflow or authorized review to act.
Never clear a lease, reset a submission timestamp or free processing proceeds to
silence an alert. Raw account data, provider references and SDK responses do not
belong in incident messages or diagnostic labels.

## Held financial cases

Financial contradictions and unresolved returns require authorized reconciliation
against normalized immutable provider evidence. Alerting does not select a winner,
repair journals, clear a financial hold, mark a payout failed, fabricate a refund
or release proceeds. A provider failure without a confirmed returned amount keeps
earmarks protected. E-04 staff authority and accepted provider economic correction
contracts remain independent prerequisites. Review can acknowledge/request/attach
evidence and keep held; it cannot authorize financial repair.

## Receipt review deadlines

The due-review signal includes pending deadlines and emitted work that has not
completed (including missing/dead outbox records). Completed blocked reviews do
not remain an overdue scheduler obligation. Inspect the original verified handover
and its unchanged three-day deadline, outbox publication and consumer result.
Do not restart the clock, replace physical proof with an ETA, or bypass missing
dispute coverage/provider authority. Reminders and actual notification delivery
have their own workflow/dependencies; this review alarm does not claim delivery.

## Validation and release boundaries

The isolated financial monitoring tests exercise real persisted payout/release/
review/deadline states, expiry ages, aggregation and exclusion after review
completion. Pure SDK tests verify finite dimensions, private canaries, failures
and freshness. Prometheus rule fixtures include positive alerts, healthy/empty
states and intentionally unconfigured providers. Validate with the existing pinned
Prometheus `promtool` workflow; the financial dashboard is automatically loaded
from the existing dashboards directory.

Alertmanager still uses its development sink. No external page, email, WhatsApp
message or bank/provider operation is sent by this integration. Production owners,
routing, thresholds, dashboard access and provider acceptance require their
separate release checks. No observability success certifies financial custody.

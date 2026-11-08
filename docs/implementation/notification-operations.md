# Notification delivery operations

These are trusted server-operator commands, not buyer/merchant/support browser endpoints. They require controlled access to the Backend runtime and its database credentials. `--operator` is an accountable reference for the audit trail; it is not authentication or authorization by itself. Do not expose this module through an HTTP route or grant server access merely to resend mail.

## Inspect without exposing content

Run inside the configured Backend runtime:

```sh
python -m api.modules.notifications.operations summary
python -m api.modules.notifications.operations list --channel email --state failed --limit 25
python -m api.modules.notifications.operations list --channel push --state uncertain --limit 25
```

The summary reports per-channel state counts, oldest queued time and expired running leases. Lists are capped at 100 and return only the technical delivery reference, channel, state, attempt count and exact update timestamp. They exclude addresses, user IDs, endpoints, subscription keys, message text and private business terms. Delivery references are operator identifiers, not buyer-facing labels.

- `queued`: waiting for an eligible attempt or safe retry.
- `running`: a committed send reservation exists; do not manually replay it.
- `accepted`: SMTP/push service accepted it; this does not prove receipt, reading or device display.
- `failed`: a definitive rejection/configuration failure or bounded retry exhaustion; inspect and fix the cause before a controlled retry.
- `uncertain`: transport loss or expired in-flight reservation means an effect may already have occurred. Never blindly resend it.
- `suppressed`: a policy, current domain state, session/subscription change or explicit operator decision prevents further delivery.

If running leases are expired, investigate the worker, dispatcher, persisted deadline and outbox health first. Do not bypass leases, edit states directly, disable locks or change business deadlines. Use existing audited outbox procedures for dead work when appropriate; do not manufacture a second source event.

## Retry a definitive failure

First fix the cause and review current account/domain/provider conditions. From `list`, obtain the delivery reference and its exact `updated_at`. Generate a fresh command UUID (for example `uuidgen`). Preview the action:

```sh
python -m api.modules.notifications.operations recover \
  --channel email --delivery-id DELIVERY_UUID \
  --action retry_failed \
  --expected-updated-at EXACT_ISO_TIMESTAMP \
  --operator ops/ACCOUNTABLE_OPERATOR \
  --reason configuration_fixed \
  --command-id COMMAND_UUID
```

Replace placeholders with inspected values. The command defaults to dry-run and writes no delivery/job/audit changes. Add `--apply` only after reviewing the preview. Other supported retry reasons are `provider_recovered` and `failure_reviewed`. The exact timestamp prevents stale recovery; a changed delivery must be inspected again.

An applied retry atomically writes an immutable audit receipt and queues one new bounded delivery budget. The previous attempt count/state/timestamp remain in that receipt. The worker rechecks current recipient eligibility, preferences, domain state, push session/subscription and configuration before any send. A retry command does not override those checks or promise delivery. Reuse the same command UUID and identical inputs after a lost CLI response: it replays the audit decision without creating another send. A reused command with different inputs is rejected.

## Resolve an uncertain send without resending

Use the stable SMTP Message-ID/provider records where available to investigate. Do not infer delivery from the absence of an error. This foundation deliberately does not let an operator convert uncertainty into a new send or fabricate accepted/delivered status.

After review, the supported no-resend action is:

```sh
python -m api.modules.notifications.operations recover \
  --channel email --delivery-id DELIVERY_UUID \
  --action suppress_uncertain \
  --expected-updated-at EXACT_ISO_TIMESTAMP \
  --operator ops/ACCOUNTABLE_OPERATOR \
  --reason reviewed_no_resend \
  --command-id COMMAND_UUID
```

Preview first; add `--apply` for the recorded decision. This suppresses further activity and does not claim the earlier message was accepted, received or read. Push uses the same interface with `--channel push`. Accepted, suppressed, queued and running records cannot be retried through this command.

## Audit and migration

Migration `e05e20261107e` creates immutable recovery receipts. Update/delete attempts are rejected by a database trigger. Receipts retain command identity, channel/delivery reference, operator, reason, prior state/attempt count/update timestamp and action result. No message/recipient/endpoint data is copied into the audit. The downgrade refuses to discard populated audit data; plan retention/export rather than disabling its guard.

Manual recovery changes only notification work. It never confirms receipt, extends an offer/reservation/return window, settles a dispute or moves funds. E-07 adds the local dashboard/alerts below; actual production paging and operational signoff remain release gates.

## Monitoring and alerts

The dispatcher collects a fixed, read-only notification snapshot on its configured
telemetry tick. The existing `FINANCE_METRICS_QUERY_TIMEOUT_MS` bounds each
collection transaction; it is shared by dispatcher workflow diagnostics. There
are no addresses, endpoint tokens, message text, prices, user/store/order labels
or arbitrary provider statuses in these metrics. `operation` is the finite
`source`/`email`/`push` vocabulary, and `outcome` is a fixed state bucket.

- `martsplaza_notifications_work_records` counts source pending/published/dead
  rows and channel queued/running/failed/uncertain/expired-lease rows.
- `martsplaza_notifications_oldest_seconds` measures the oldest relevant due,
  failure or lease timestamp. Future retry times do not become overdue work.
- `martsplaza_notifications_collection_up` records whether the last bounded
  collection succeeded; failure is not a zero backlog.
- `martsplaza_notifications_collection_age_seconds` exposes stopped snapshots.
  Last observations remain visible during a collection failure, with unhealthy
  collection state and increasing age rather than invented healthy zeroes.

The provisioned **MartsPlaza notification operations** Grafana dashboard shows
these signals. Alert rules carry `owner: engineering` and this runbook link:
`NotificationDiagnosticsUnavailable`, `NotificationDiagnosticsMissing`,
`NotificationDiagnosticsStale`, `NotificationDeliveryDelayed`,
`NotificationOutcomeUncertain` and `NotificationRecoveryOverdue`.

For a delayed queue, check dispatcher/worker/broker health, source receipts and
current domain eligibility before replaying anything. For an expired lease or
uncertain send, use the audited recovery CLI above: uncertain external effects
must not be blindly resent or relabeled as accepted. Definitive failures can be
retried only after fixing their cause and confirming current recipient/domain
eligibility. A suppressed obsolete event is normally correct, not a reason to
revive an expired offer, canceled order or revoked permission.

For missing/stale diagnostics, check exporter/Collector reachability, Prometheus
scraping and the bounded read transaction separately from business work. Never
stop payment, refund, order or notification transactions solely because telemetry
export is unavailable. Alert receipt itself is not proof of a business failure;
open the canonical operational records with authorized server access.

The development Alertmanager receiver is a bounded internal-only capture service
in `observability-health`. It stores at most 100 alert names/status values,
without payloads, destinations or message contents; no host port is exposed.
This verifies actual delivery, but is not a production paging destination.
Configure real engineering/operations receivers, credentials and escalation
ownership through deployment configuration before launch (DEC-07). Do not send
synthetic drills to customer or production notification channels.

Public monitoring configuration must be readable by the containers' service
users even when a workspace was created with a restrictive umask:

```sh
chmod a+r ops/observability/*.yaml ops/observability/dashboards/*.json ops/observability/alert_capture.py
```

These files contain no secrets. Do not broaden permissions on `.env`, VAPID,
SMTP, endpoint-encryption or other credential files. Reload Prometheus and
Alertmanager after changing their rule/receiver files; restarting only the probe
container does not reload an already-running Alertmanager configuration.

Local acceptance commands:

```sh
python scripts/verify_notification_observability.py
python scripts/verify_local_observability.py --collector-outage
```

The notification probe emits a synthetic diagnostic signal through the real
OTLP/Prometheus rule/Alertmanager path, waits for the actual five-minute threshold,
and clears its signal in `finally`. It creates no notification/business record
and calls no financial or customer provider. The outage drill uses the isolated
verification database/queues, temporarily stops only the development Collector
and restores it in `finally`. Run database-based drills sequentially with other
integration/browser tests. Both commands require the local observability Compose
profile and this workspace's managed Docker socket.

The development receiver has a 64 MB memory budget for its HTTP server plus
concurrent readiness/verification probes. Tempo local-blocks processing requires
`metrics_generator.traces_storage.path`; the checked-in configuration keeps it
on the existing persistent trace volume. After updating an older environment,
restart Tempo and verify readiness before running trace/outage acceptance. Do not
delete its volume to make a failed readiness check disappear.

All Compose services, including the broker and tracing backends, use bounded
Docker logs (three 10 MB files and a non-blocking 1 MB buffer). Changing Compose
logging settings requires recreating existing containers; a restart alone keeps
the old log configuration. Preserve named volumes, and never use `down -v` to
recover disk space. The Docker log ring is a diagnostic buffer, not an audit or
retention store; immutable business receipts remain in PostgreSQL. The 64 MB
receiver budget preserves the checked six-GiB total Compose memory envelope.

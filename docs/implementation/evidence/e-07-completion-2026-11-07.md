# E-07 application completion — 7 November 2026

Revision: Backend `3d9f075` and Frontend `fd5a940` plus the cumulative E-07
changes committed with this report. This evidence supersedes earlier E-07
remaining-work lists; it does not establish production readiness.

## Delivered scope

Seller-review decisions, paid orders, dispatch, pickup readiness, verified
handover and exact buyer receipt now produce recipient-specific notifications.
The atomic activity bridge adds cancellation, fulfilment extensions, disputes,
returns, resolutions, assigned support work, authoritative refund/withdrawal
outcomes and booked item releases. Original offer deadlines and actual
reservation-expiry records supply expiry alerts without inventing new schedules.
Existing receipt reminders retain their original clocks. The detailed source and
privacy contracts are in [workflow notifications](../workflow-notifications.md).

Sources share the caller's database transaction and rollback/savepoint. Stable
source identities, durable outbox/inbox receipts and per-channel work identities
make retries idempotent. Workers re-read current scope, merchant access, staff
grants/assignments and canonical financial outcomes before delivery. Notifications
never move funds, change stock or confer support authority. Refund credit
mismatches remain reconciliation work, never successful-refund announcements.

The dispatcher exports bounded read-only backlog/age/failure/lease diagnostics,
with collection failures and stale observations visible. The provisioned Grafana
dashboard, six Prometheus alerts and audited recovery runbook cover delayed,
uncertain and failed work. Development alerts use an internal bounded receiver;
production escalation remains an explicit deployment gate. Frontend notification
navigation permits only known same-origin conversation, buyer/merchant order,
support and payout screens, whose existing API authorization remains mandatory.

## Validation

All database/browser/broker checks ran sequentially against isolated synthetic
accounts and `backend_verify`. No live financial, delivery, SMTP or push provider
was called; SMTP delivery acceptance used local Mailpit.

| Check | Command / result |
| --- | --- |
| Complete backend verification | `MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification -q --tb=short`: **1,202 passed, 10 skipped**, 506.02 s. Broker-opt-in checks remain separate; skipped checks are not claimed as passed. |
| Final activity/financial negative checks | Same integration flag with `verification/test_notification_activity.py`: **9 passed**, 7.31 s; includes an additional bank-credit mismatch case added after full-suite collection. |
| Real RabbitMQ/Celery notification delivery | `MARTSPLAZA_BROKER_TESTS=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_notification_broker.py -q --tb=short`, with dedicated `martsplaza_verify` vhost and unique `verify.tasks.*` / `verify.dead.*` queues: **5 passed**, 30.36 s. Credentials were loaded privately from local Compose configuration. |
| Real API/browser notification flow | From Frontend: `MARTSPLAZA_BROWSER_INTEGRATION=1 MARTSPLAZA_BROWSER_NOTIFICATIONS=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npx --no-install playwright test --config playwright.config.ts`: **1 passed**, 35.0 s; inbox pagination, saved preferences, revision conflicts, push subscription flow and safe conversation navigation. |
| Frontend acceptance | Production webpack build, notification-link policy tests, focused ESLint and Prettier checks passed. No redesigned screen or provider-backed device delivery is claimed. |
| Rule evaluation | `docker exec -i backend-prometheus-1 promtool test rules /dev/stdin < ops/observability/rules.test.yaml`: **SUCCESS**, including notification uncertainty threshold and failed diagnostics. |
| Actual notification alert | `.venv/bin/python scripts/verify_notification_observability.py`: **PASS** through real OTLP export, the actual five-minute Prometheus firing threshold, Alertmanager and the local capture receiver. Synthetic signal cleared afterward. |
| Actual provisioned dashboard | Authorized Grafana API returned UID `martsplaza-notifications`, four panels and `provisioned: true`. No credentials were logged. |
| Trace/log/metric and export-outage drill | `.venv/bin/python scripts/verify_local_observability.py --collector-outage`: **PASS** for API → PostgreSQL → RabbitMQ → worker trace parentage in Tempo, correlated Loki logs, Prometheus metrics and absence of private canaries; **PASS** for committed command/outbox/worker receipt during actual Collector outage. Collector restored in cleanup. |
| Static checks | Full Ruff checks/format for new notification modules/tests/probe/receiver; focused syntax/import-use and whitespace checks for changed code; tracker generation/check. |

## Findings repaired during validation

- Newly emitted domain notifications exposed verification-fixture leaks into
  dispatcher tests. Cleanup now snapshots and removes only each test's newly
  created notification source/deadline/delivery records on `backend_verify`.
  Existing source records and application databases are never cleaned by this
  fixture. The complete suite then passed.
- The workspace filesystem triggered Elasticsearch's disk-watermark allocation
  block. Real search checks used the same Elasticsearch image/endpoint with
  temporary memory-backed test data. The existing `backend_search-data` volume
  was preserved and restored afterward; thresholds were never weakened. This
  establishes functional search acceptance, not production disk capacity.
- Running the development alert receiver plus probe exceeded its old idle-only
  32 MB memory budget; its limit is now 128 MB. Public monitoring configuration
  requires read access for container users; secret-file permissions are unchanged.
- Tempo's enabled local-blocks processor lacked its required trace WAL path.
  Added persistent `metrics_generator.traces_storage.path`; readiness and the
  full telemetry/outage drill then passed. Existing trace data was retained.
- The final negative refund test initially expected an alert source for conflict
  evidence. The domain correctly records a conflict and emits no terminal-success
  source; the assertion now explicitly verifies that stronger suppression.

## Deployment and remaining acceptance

No E-07 schema migration is required. Deploy compatible workers before enabling
new API producers; both use the shared source registry. Reload monitoring rule,
receiver and Tempo configuration, and recreate the development health receiver
when applying its new command/memory budget. Preserve database, search and trace
volumes. No user-selected host ports changed.

E-07 is **implemented**, not production verified. Before launch, named owners
must complete DEC-07 SLO/security/recovery signoff and configure real paging and
escalation receivers. E-05/DEC-10 still require production SMTP sender/domain and
real-device Web Push acceptance. DEC-11 web/CDN acceptance and financial/delivery
partner onboarding remain with their existing release gates. No notification can
substitute for verified provider evidence. Next in sequence is **R-01**, critical
browser/integration and invariant acceptance on the release candidate.

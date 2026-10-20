# F-04 — durable outbox, queues and deadlines

Recorded 2026-10-20. Owner: Codex (engineering implementer).
Backend base: `7fb42bcdf4615d28ef47a76742b0f3f3c21ae0e1` plus prior uncommitted
F-02/F-03/F-06 work. Manifest: `f-04-source-snapshot.json`. No commit/push or
production deployment. Python 3.14.8, PostgreSQL 16.15, RabbitMQ 4.1.6, Celery 5.6.3.

## Acceptance evidence

1. Domain/outbox atomicity: `enqueue` joins the caller's session. Real PostgreSQL
   tests roll back an actual user update and its event together. The AMQP adapter
   declares durable shared topology, sends ID-only JSON/persistent messages with
   mandatory routing and publisher confirms, and marks publication only afterward.
   A real RabbitMQ confirmation followed by injected `before_commit` failure leaves
   the record pending; republishing the same ID completes one receipt.
2. Idempotent handling: row locks plus receipt/domain updates in one transaction
   prevent repeated effects under duplicate/concurrent sessions. Failure rolls back
   a partially applied user update. Handler retries, broker failures and missing
   receipts are bounded; dead records retain sanitized class/count metadata and
   generate an outbox-backed DLQ notice. Real worker tests verify both application
   DLQ notices and rejected malformed task delivery through Rabbit's native DLX.
   Replay rejects completed work and atomically records actor/reason/prior counts.
3. Recovery: overdue persisted deadlines are promoted once into stable outbox IDs;
   cancellation and promotion rollback are tested. A replacement session factory
   recovers overdue state. Real broker tests kill/restart a worker between jobs and
   deliver work published while it was offline. The actual Compose dispatcher was
   stopped, an overdue operational deadline committed, then restarted; it promoted,
   published and consumed the event once. A second final-image smoke passed too.

This is a framework skeleton. Only operational `system.health` is registered.
Legacy post-commit callbacks and domain workflows are not all converted. External
provider effects need explicit idempotency/versioning/reconciliation; no generic
exactly-once or financial release guarantee is claimed.

## Commands/results

- `DB_NAME=backend_verify .venv/bin/python -m alembic upgrade head`: passed to
  **c42d7e108fa3** (four new tables, indexes and constraints).
- Disposable generated `backend_verify_migration_<hex>` database: full
  `alembic upgrade head`, `downgrade b91e2a7c604d`, `upgrade head`: passed. Database
  removed in cleanup; no application database/volume was dropped.
- `.venv/bin/python scripts/run_local_broker_verification.py`: **73 passed** in
  final run, no skips. It prepares only the isolated local `martsplaza_verify`
  vhost, supplies its URL privately and invokes `run_verification.py --broker`.
  Four live-broker tests use random test queues and real subprocess workers.
  The suite also includes PostgreSQL transaction/concurrency and pure guard tests.
- `.venv/bin/python scripts/run_verification.py`: **47 passed, 26 intentionally
  skipped** integration/broker cases. This run alone is not broker completion.
- Ruff F401/F821 checks on jobs/worker/verification/local broker runner: passed.
  Existing verification files received formatting changes, without intended
  behavioral changes; existing database/password checks passed in the full run.
- `git diff --check`: passed.
- YAML parse/structural assertions: isolated CI RabbitMQ service and `--broker`
  verification command present. Actual GitHub CI run not performed.
- Source-only dev image built with `Dockerfile.incremental.dev`: installed runtime
  versions matched the lock. Backend image subsequently repacked locally for VFS
  and received the final broker socket-timeout source patch. Full release image
  rebuild/provenance verification was not performed in this slice.
- Compose app migration/API/worker/dispatcher startup: passed after storage/broker
  recovery. Final refresh used `up -d --no-deps --no-build --wait` for API, worker
  and dispatcher against the already migrated database.
- Container SHA-256 comparisons for worker/service/broker/pump modules: exact
  match with current source. Final operational deadline->broker->receipt: passed.
- Operator `jobs.admin failures --limit 5`: `[]` in normal development database
  after synthetic operational success. Replay's core audit/guard paths were tested
  against synthetic fixtures, not a real financial/customer action.
- Elasticsearch restored with its preserved volume/cached image and reached healthy
  readiness. Final service inventory records 15 running containers, with native and
  aggregate HTTP readiness healthy. No new startup/load benchmark is inferred.
- Implementation tracker regenerate/check: passed with all acceptance refs attached.

## Operational findings and boundaries

The host has 8 GiB cgroup memory and 32 GiB Docker-VFS disk. Repeated image/rootfs
copies caused full-disk conditions. Completed migration containers and this session's
unused cache were removed; new development containers were stopped/recreated while
all data volumes were preserved. A full disk once prevented sandbox setup; cleanup
needed an escalated command. Existing PostgreSQL/Redis/search/broker volumes were
never removed or reset. Some host OOM counters were nonzero during the constrained
session; this is not evidence of an OOM-free stress/soak run.

The root RabbitMQ vhost developed an unresponsive queue during these storage
conditions. Reclaiming space and restarting RabbitMQ restored readiness without
purging queues. Development workers disable unnecessary gossip/mingle. Health uses
a direct control ping with a larger timeout; dispatcher health uses a lightweight
heartbeat check, not a second full Celery process. These do not replace lag/failure
alerts; F-05 adds instrumentation and operational alerting.

Search was paused temporarily, then restored. Disk ended about **27/32 GiB used,
3.7 GiB available**. Current configured memory caps total **5536 MiB**, below the
6 GiB development container budget; no new peak/load guarantee. The local backend
and selected infrastructure images are VFS derivatives, not production artifacts;
normal tracked Dockerfiles/pins remain the source for release builds. Fresh full
builds may need larger disk or reduced active profiles. See runbooks for exact scope.

No real payment/email/refund, managed-provider TLS handshake, production HA/quorum
validation, network partition matrix, financial workflow authority test, full
legacy-effect migration or external security clearance occurred. Test boundaries
include injected DB commit loss and a real worker kill between jobs, not every
possible process/power-loss instant. Queue type/topology changes require versioned
names and reviewed cutover. Classic dev Rabbit does not imply production HA.

CLI actor attribution trusts OS/database operator access; future support endpoints
must provide authenticated identities/RBAC and their own financial controls. Replay
ORM audit rows are not by themselves tamper-resistant audit infrastructure. All
launch gates and provider decisions remain independently pending.

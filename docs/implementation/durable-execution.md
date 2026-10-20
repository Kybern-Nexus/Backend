# Durable execution foundation

F-04, 2026-10-20. Implemented infrastructure skeleton, not a migration of all
legacy effects or a claim that marketplace/payment workflows are complete.

## Transaction and delivery contract

`api/infrastructure/jobs/service.py` provides `enqueue(db, event_type, refs)`.
Call it using the **same SQLAlchemy session/transaction** as authorized domain
writes, after flushing any generated domain IDs. A rollback removes both domain
changes and the event. Helpers never commit their caller's transaction. Events
contain a bounded type/schema and UUID references only, not chat bodies, private
minimum prices, signing keys, bank details or provider response bodies.

The dispatcher promotes due persisted deadlines and selects outbox records with
`FOR UPDATE SKIP LOCKED`. Independent dispatchers can process different rows.
It holds one row lock through bounded socket IO and RabbitMQ publisher confirmation,
then commits the publication state. This has a lock-duration/throughput tradeoff;
load/pool sizing belongs to R-02. A broker-confirmed message followed by a failed
PostgreSQL commit can be published again. The envelope carries the same event ID.
Never advertise exactly-once broker delivery.

The Celery adapter routes ID-only JSON tasks to the configured durable direct
exchange/queue. Persistent messages, publisher confirms, mandatory routing and
shared topology declarations are used. Worker ACK is late; lost workers reject
unacknowledged delivery. An inbox receipt (event ID primary key), handler's database
changes and completed state commit together while the event row is locked. Repeated
or concurrent delivery therefore does not repeat that database effect.

One event ID represents **one logical handler**. For fan-out, atomically create
separate downstream event IDs; do not register independent handlers against one
receipt. The foundation registers only `system.health` (operational no-op with a
receipt). Domain slices add reviewed handlers. Unknown types/schema versions fail
closed and are quarantined. Handlers must not commit/rollback the supplied session.
Current handlers are database-only; external adapters must explicitly add provider
idempotency/versioning and reconciliation. A local receipt cannot make an external
payment, email or search API transactional with PostgreSQL.

## Retry, failure and replay

PostgreSQL stores attempts, next eligible time, completion and sanitized error
**class**, not exception text. Exponential retry delay is capped. Persisted retry
state is independent of Celery ETA timers or process-local scheduling.

Defaults: five handler attempts, eight publication attempts, base retry 2 s,
maximum delay 300 s and receipt visibility 60 s. Confirmed-but-uncompleted events
can be sent again after visibility expiry; a locked in-flight handler is skipped.
Redispatch is bounded too: after the publication budget expires without a receipt,
`ReceiptTimeout` quarantines the work. Persistent outages therefore need operator
review/replay rather than accumulating unlimited duplicates. Limits, poll interval,
batch size and queue/exchange/type are settings/`MP_*` Compose overrides.

Failure produces a durable dead record and a separate outbox-backed dead-letter
notice containing IDs only. RabbitMQ also routes rejected/poison tasks to a DLQ.
The execution worker never consumes the DLQ. If publishing the dead-letter notice
fails, its own failed record remains visible; no recursive failure-message loop is
created. The authoritative failure state remains PostgreSQL even if a DLQ is lost.

An authorized operator can inspect sanitized metadata:

```sh
.venv/bin/python -m api.infrastructure.jobs.admin failures --limit 50
.venv/bin/python -m api.infrastructure.jobs.admin replay \
  --event-id EVENT_UUID --actor-id OPERATOR_UUID --reason-code operator.retry
# After reviewing the cause, add --execute to commit the replay.
```

Replay is restricted to dead, uncompleted events. It resets attempts/state and
inserts `work_replay_audit` **in the same transaction**, retaining actor, structured
reason and previous counts. Completed events/receipts cannot be replayed. Old DLQ
messages can outlive resolution; always check database state first. The CLI trusts
OS/database operator access: a supplied actor UUID records attribution, not proof
of identity. It is not a public/admin HTTP endpoint. E-04 must supply authenticated
identity, RBAC and appropriate financial controls; tamper-resistant audit permissions
and retention are not established by an ORM table alone.

## Deadlines and crash recovery

`schedule(db, type, refs, due_at)` stores a timezone-aware UTC-compatible due time
and stable event ID in the caller's transaction. The polling dispatcher promotes
an overdue pending deadline and writes its outbox event atomically. New processes
scan persisted state, including deadlines missed while offline. Cancellation locks
the deadline and succeeds only before promotion. After promotion, the eventual
handler **must revalidate current domain state/version/authority**; a due timestamp
is not permission to expire a paid deal, refund or release money automatically.
There are no hardcoded offer/reservation/payment business durations in this layer.

Recovery boundaries covered: domain rollback; handler rollback; concurrent duplicate
processing; skipped locked publisher rows; broker confirmation followed by database
commit failure; missing receipt redispatch/quarantine; overdue/cancelled deadlines;
and deadline-promotion transaction interruption. A live broker test kills/restarts
a worker between jobs. Tests do not simulate every possible kernel/power failure.

## Runtime and queue topology

Migration head `c42d7e108fa3` adds `outbox_events`, `inbox_receipts`,
`work_replay_audit` and `persisted_deadlines`; relevant state/attempt constraints and
due-state indexes are included. A fresh migration chain, F-04 downgrade and re-upgrade
were exercised on a disposable database, then that test database was removed.

The Compose `app` profile now includes a 128 MiB dispatcher with a lightweight
heartbeat-file health check; the worker uses a direct, bounded control ping.
The dispatcher heartbeat means its DB polling loop is progressing, not that every
job succeeded. F-05 must alert on dead/old pending work and DLQ conditions.
Single-process development workers disable gossip/mingle; business state does not
rely on peer discovery. Production pool/concurrency/HA and capacity remain to test.

Queue default is now `martsplaza.tasks.v1`, avoiding in-place mutation of the old
bootstrap queue's immutable arguments. Queue type is configurable (`classic` default,
`quorum` available), not silently downgraded. Changing immutable topology requires
new/versioned queue names plus a reviewed drain/cutover. Classic single-node dev
RabbitMQ does not prove quorum/managed-provider HA or financial custody capability.
AMQPS verifies both the certificate chain and broker hostname; custom CA is explicit.
No live managed TLS handshake was performed in this slice.

## Verification

```sh
.venv/bin/python scripts/run_verification.py --integration
# Local RabbitMQ from Compose; creates only the isolated verification vhost:
.venv/bin/python scripts/run_local_broker_verification.py
# CI uses its ephemeral broker via TEST_BROKER_URL and runs:
.venv/bin/python scripts/run_verification.py --broker
```

Broker tests require loopback and vhost `martsplaza_verify`; per-run work/DLQ names
are randomized and cleaned up. Normal application queues are not purged. Integration
fixtures use synthetic users and delete only their own UUID-tagged data. The worker
runs in a real subprocess, not Celery eager mode. External provider HTTP/email remain
blocked/mocked. Full checked suite: 73 passing tests at this slice's final run.

The real Compose dispatcher was stopped, an overdue operational health deadline
committed, and the dispatcher restarted: promotion, confirmed publication and one
worker receipt completed. No real order/payment/refund/email was triggered.

## Current cloud storage constraints

This 32 GiB Docker-VFS workspace remains too tight for all image layers, builds and
all optional profiles together. Elasticsearch was temporarily stopped/removed for headroom, preserving its cached
image and named data volume. It was restored after cache cleanup: all application,
queue, search and observability services are running and healthy at verification.
Pause optional profiles before future builds as needed; never delete the search
or existing database volumes to make room. More disk is preferable for a
persistent full-stack environment. See [Compose runbook](../development/compose.md).

A source-only development image rebuild validated installed dependency versions
against the runtime lock. The local backend image was repacked, then received the
final broker timeout source patch; container module hashes were checked against the
working tree. These are development derivatives, not production/attested artifacts.
Use the full normal Dockerfile for dependency changes and release/CI builds.
`Dockerfile.incremental.dev` refuses missing/mismatched runtime versions, but does
not certify package artifact hashes or production provenance. No image was pushed.

During recovery, a full filesystem left a root-vhost queue unresponsive. Freeing
space and restarting RabbitMQ preserved volumes and restored worker readiness.
Some worker startups/retries and host OOM counters were observed during this constrained
session; do not claim a clean stress/soak run from the final healthy state. No reset
or purge of application queues/data was used. Load, disaster recovery, instrumentation,
legacy effect cutovers and release security gates remain separate tracked work.

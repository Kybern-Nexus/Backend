# Database recovery and restore rehearsal

R-04 engineering work, begun 2 December 2026. Full recovery acceptance remains
open under R-01 and DEC-07. Shipbubble/provider acceptance stays separately tracked.

## Targets and scope

The owner selected proposed launch targets on 2 December: **15-minute RPO**
(maximum data loss) and **one-hour RTO** (restoration of usable service). These are
planning targets, not production guarantees. A local SQL restore time is only one
part of RTO: detection, incident coordination, infrastructure, keys, reconciliation,
validation and reopening also take time. Production backup cadence, WAL/PITR,
off-host retention, operational owners and representative-volume rehearsals remain
required before asserting either target.

The provided rehearsal copies **only loopback `backend_verify`**, never the app,
integration, provider-acceptance or production database. It exports a consistent
PostgreSQL snapshot, makes a custom-format dump, restores to a generated
`martsplaza_restore_<random>` database and checks data/schema integrity. The
PostgreSQL container must match the source server's system identity. It does not
start application processes, queue consumers, provider adapters or money operations.

The dump is temporary with directory mode 0700 and file mode 0600. Passwords travel
in inherited environment variables, not process arguments. Raw dumps, table rows,
SQL errors and credentials are not printed or written to the aggregate report.
Normal and handled-failure cleanup removes the dump and only its generated target;
it never drops a caller-supplied database. A killed process/host can leave a target;
an operator must check ownership and remove that specific rehearsal target rather
than deleting every database matching a prefix.

## Running the local rehearsal

Use the existing isolated PostgreSQL verification setup, current migrations and
local virtual environment. The PostgreSQL container must contain matching `pg_dump`,
`pg_restore` and `psql` tools. This project uses the tools bundled with PostgreSQL 16.
No client or installer is added to the application runtime image. Use an isolated
lab role that can inspect server identity and create/drop disposable databases;
do not expand the production application role for this rehearsal.

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/rehearse_database_restore.py --output var/private/recovery/latest-report.json
```

Set existing `TEST_DB_HOST`, `TEST_DB_PORT`, `TEST_DB_USER` and `TEST_DB_PASSWORD`
for your isolated lab if needed. Only loopback is accepted; the source name is
fixed to `backend_verify`. Use `--postgres-container` or `TEST_POSTGRES_CONTAINER`
if your lab container has another name. CI passes the actual PostgreSQL service
container ID instead of assuming a Compose container name. No port is changed.
The tool refuses a different source or a mismatched Docker PostgreSQL server.

Behavioral regression, with synthetic payment/provider fixtures and blocked live
provider calls:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_database_restore.py --tb=short
```

CI also runs the standalone command after verification and retains only
`recovery-report.json` as `database-recovery-rehearsal` for 14 days using the
existing immutable artifact action. No dump or credentials are uploaded. Hosted
execution remains separate from local workflow validation.

The report contains local backup/restore/total times, archive byte count, table and
row counts, matching flags and cleanup status. It does not include record contents,
provider references, dump links, customer information or production SLO approval.

## Integrity and behavior checks

- Every public table row is hashed from the same exported snapshot as the dump.
- Logical columns, check/FK/unique constraints, index properties and predicates,
  triggers, functions and sequence state are compared after restore. Dropped
  physical column slots are normalized to logical order. PostgreSQL's planner
  normalizes equivalent cast/array spellings when dump SQL is reparsed; changed
  logical constraints/predicates must still fail comparison.
- Current Alembic revision and immutable journals are included in the row checks.
- Synthetic completed jobs retain their inbox receipts and do not execute again;
  pending work can execute once, and future persisted deadlines remain present.
- Encrypted courier evidence can be read with the retained test key; an uncertain
  cancellation retains its submission fence and does not send another request.
  Database triggers remain effective on the restored copy.
- An interrupted restore removes its generated target and leaves the source intact.

This does not prove production ownership/grants, managed PITR, Redis/broker/media
restore, physical replication/failover, or every adapter's restored behavior.

## Incident sequence before restoring actual service

1. Assign incident command, data/recovery execution, financial reconciliation and
   support/customer communication owners. Preserve audit/evidence; record the
   incident time, last known-good backup and applicable release/artifact versions.
2. Stop ingress that can create new obligations and pause dispatchers, consumers,
   deadlines and all provider writes. Preserve outbox/inbox, unknown outcomes,
   callbacks and existing provider obligations. Do not purge queues or reset fences.
3. Restore to a quarantined destination. Keep all application/worker processes
   stopped and provider-write credentials/network access withheld. Independently
   restore the required secret/key versions and service configuration; the database
   alone cannot decrypt provider records or restore object storage content.
4. Verify data/schema, ledger/stock invariants, history, schema/application/job
   compatibility and the selected release image. Prefer an application rollback
   compatible with the restored schema; never stamp or downgrade past durable
   financial history merely to make startup succeed.
5. Reconcile canonical provider activity from **the backup checkpoint through the
   present**, including operations absent from the restored database. A provider
   payment, payout or refund after the checkpoint can exist even when its local
   fence was lost. Resolve missing bindings and unknown outcomes with independent
   provider evidence; never blindly recreate or replay them.
6. Restore/rebuild nonauthoritative caches and search projections. Reconcile
   queues from database work receipts and persisted deadlines in controlled batches.
   Handle expired sessions and web-push/email permissions without inventing success.
7. Validate buyer/merchant/support flows, notifications and alerts with identified
   owners. Reopen reads and local work first; provider writes need their own explicit
   reconciliation sign-off. Record actual recovery time and the data-loss interval.
8. Capture incident communications, residual obligations, follow-up tasks and the
   accountable reopening decision. A green local rehearsal cannot authorize launch.

## Remaining acceptance

Choose and verify managed backup/PITR and retention/encryption/access controls;
restore realistic volume with off-host backups and independently held keys;
rehearse external operations lost after the checkpoint; test release/schema/job
compatibility, broker/search/media recovery, alert routing and actual owner response.
R-04/G-06 stay open until that evidence exists.


Local execution on 2 December matched 173 tables / 638 rows, with 0.195 s backup,
0.992 s restore and 1.923 s total on a 745,557-byte synthetic archive. The focused
restore/queue/CI regression passed 48 checks. See
[the scoped evidence](../implementation/evidence/r-04-local-restore-2026-12-02.md).

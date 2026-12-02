# R-04 isolated restore rehearsal — 2 December 2026

Backend `f92a785` plus restore/CI working tree. Full R-04/G-06 stays open;
R-01 and DEC-07 prerequisites are not bypassed. The owner selected proposed
15-minute RPO and one-hour RTO planning targets, not verified production guarantees.

## Implemented scope

`verification/database_restore.py` exports a repeatable-read snapshot of local
`backend_verify`, uses the matching PostgreSQL container's custom-format dump and
single-transaction restore tools, and checks a generated disposable destination.
It refuses other source names/hosts and verifies PostgreSQL server identity before
using Docker. Credentials are environment-only; raw archives are private and
removed. No application/worker process or real provider adapter is started.

All public table rows, logical columns, constraints, indexes/predicates, triggers,
functions and sequences are checked. Physical dropped-column slots and equivalent
cast/array expression spellings change when PostgreSQL reparses dump SQL, so
logical order and planner-normalized predicates are compared. Negative checks
prove changed constraint semantics and partial-index predicates are still detected.
Ownership/grants, managed backup/PITR and off-host encryption/retention are outside
this local scope; they are required in the operational runbook.

The restored synthetic scenario preserves completed-work receipts, executes pending
local work once, retains future deadlines, decrypts saved courier evidence using
its retained test key, and does not repeat an uncertain cancellation submission.
The restored database's submission-fence trigger still refuses mutation. These
checks cover records present in the snapshot; external operations after the
checkpoint require reconciliation before reopening writes.

A deliberate restore failure verifies target cleanup and unchanged source data.
Wrong database/host/container inputs are rejected before subprocess execution.
The source application and deployed databases are not modified by the rehearsal.

## Executed verification

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_database_restore.py verification/test_durable_jobs.py verification/test_ci_security.py --tb=short
```

**48 passed**, no failures/skips. The shared test database contained unrelated
pending work, exposing four existing publication-test isolation failures. The
module-local fixture now holds existing pending work/deadline row locks for the
duration of those tests. Production SKIP LOCKED publication and original exact
retry/duplicate assertions remain unchanged; no retained records are deleted.
All four failures are resolved in the passing run.

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/rehearse_database_restore.py --output var/private/recovery/latest-report.json
```

Standalone result:

| Measurement | Result |
| --- | --- |
| Source | Isolated synthetic `backend_verify` |
| Tables / rows matched | 173 / 638 |
| Data / logical schema match | true / true |
| Custom dump size | 745,557 bytes |
| Backup time | 0.195 s |
| Restore time | 0.992 s |
| Total rehearsal time | 1.923 s |
| Temporary database removed | true |
| Application workers started | false |
| Production recovery verified | false |

These are low-volume local measurements. They do not establish backup cadence,
realistic RTO, maximum production data loss, financial reconciliation or reopening.

Final CI workflow/security checks: `verification/test_ci_security.py` **29 passed**
(overlaps the 48-test run); immutable action-reference checker, production security
Ruff, new-tool F/I/S checks and diff checks passed. No new dependency/action version,
app configuration, migration or frontend change. CI uses its PostgreSQL service
container ID, runs the standalone rehearsal and uploads only the aggregate JSON
with the existing immutable upload-artifact action. Hosted execution is not claimed.

## Remaining R-04 acceptance

- Select/provision and validate actual managed backup/PITR, off-host retention,
  restore permissions, owner roles and independently recoverable secret/key versions.
- Exercise realistic data volume, post-checkpoint provider activity, stock/ledger
  reconciliation and real service restoration against the proposed RPO/RTO.
- Rehearse release/schema/in-flight-job compatibility, staged rollback, emergency
  controls, broker/search/media recovery and a quarantined application restart.
- Demonstrate deployed alert routing, named incident/support/security owners,
  communications and an accountable reopening decision.

See [the operational runbook](../../operations/database-recovery.md). Shipbubble's
fee return, waybill/physical delivery, signature and recipient-proof gates remain
separate; the accepted Payluk/store-pickup scope is unchanged.

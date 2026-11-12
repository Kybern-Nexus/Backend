# R-02 large-backlog lane query plans

## Finding and change

A private 50,000-row notification backlog plus one row for each other lane exposed a selection cost hidden by small correctness fixtures. The generic `(status, available_at)` index did not provide the lane predicate and complete `(available_at, id)` order. Rare lanes filtered over 50,000 unrelated rows; selecting the next notification also scanned/sorted its whole eligible set.

Added five partial lane indexes through concurrent Alembic migration `r02a20261112a`, retaining the generic index/primary key and job protocol. Index predicates are frozen. ORM metadata uses current routing and a regression checks its equivalence to those frozen predicates. Publication and the probe now share the exact statement builder, including `FOR UPDATE SKIP LOCKED`; profiling uses the real driver-bound parameters, avoiding literal LIKE-pattern re-escaping.

The profiler creates only a private temporary clone in `backend_verify`, seeds synthetic reference-only work, analyzes it and compares generic indexes to the actual frozen migration predicates. No real outbox rows/statistics are modified. The clone is dropped at transaction completion. Limits reject invalid workloads or production targets before connection setup. Local PostgreSQL version: **16.15**.

## Measured warm-cache costs

Five samples per lane on the same 50,004-row temporary dataset:

| Lane | Generic-index median ms | Lane-index median ms |
| --- | --- | --- |
| Critical | 11.337 | 0.017 |
| Dialogue | 8.637 | 0.031 |
| Notifications | 60.926 | 0.028 |
| Search | 8.887 | 0.018 |
| Dead-letter publication | 8.056 | 0.015 |

Every optimized plan used its matching partial index and removed zero rows by filtering. Rare-lane baseline plans removed 50,003 rows; the notification baseline had 50,000 eligible rows to consider before choosing one. These are database execution costs from a warm synthetic probe, not end-to-end publication/API latency, cold-cache costs or a production capacity/SLO claim. Index write/storage and build costs still require production qualification.

## Migration and focused checks

The migration was applied to the isolated verification database. A real Alembic downgrade to the immediately preceding revision and upgrade back succeeded, with all five indexes ready/valid afterwards. The round-trip helper refuses other hosts/databases, newer heads and an unexpected initial revision. The verification table was not populated with the 50,000-row probe: that data exists only in its private temporary clone.

Focused query-plan, frozen-predicate, installed-index, fairness, monitoring and durable-job checks passed **38 tests in 9.90 seconds**. The plan regression uses a separate private 10,000-row clone and asserts index use/no cross-lane filtering, rather than fragile wall-clock thresholds. Predicate compatibility covers eligible/ineligible statuses and exact/near-prefix types. Existing job protocol behaviour remains asserted.

Reproduction and safe concurrent-build recovery are in `docs/operations/worker-queues.md`. Concurrent DDL is not atomic; partial/invalid builds must be inspected and cleaned up before retry, not skipped with `IF NOT EXISTS` or hidden with stamping. No production database was migrated by this work.

## Final regression

The complete isolated backend/broker suite passed **1,352 tests in 409.41 seconds (6 minutes 49 seconds)** against the restored index migration head. This includes the private plan regression, frozen predicate/status equivalence, installed validity/order checks and existing job/payment/stock/notification behaviour.

Aggregate plan evidence: `r-02-outbox-query-plans-2026-11-12.json`. Migration proof: `r-02-outbox-migration-proof-2026-11-12.json`. Source snapshot: `r-02-outbox-query-source-2026-11-12.json`, based on Backend `bb1c35a`. New-module Ruff, import/format checks, source-hash, single migration head, tracker, release-map and whitespace checks passed. No ports, services, queue protocol, business data or provider integration were changed by the index migration.

R-02 remains in progress for sustained end-to-end queue saturation, representative production data/hardware/SLO qualification, managed failover, live provider/CDN/device and independent operational acceptance. This resolves the measured cross-lane database scan cost rather than declaring production capacity.

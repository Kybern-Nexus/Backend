# R-02 five-minute paced mixed-traffic baseline

## Workload

The probe now accepts `--cart-pause-seconds` between 0.1 and 3 (default unchanged at 0.1), allowing a longer observation window without removing the 100-round/four-buyer limits. This run uses 100 rounds and a three-second pause per buyer: at least five minutes of paced mixed browsing, private cart reads and writes. This is a low-rate local soak, not a saturation test or a realistic launch traffic model.

```sh
.venv/bin/python scripts/reliability_probe.py --requests 40 --concurrency 1 8 \
  --cart-rounds 100 --cart-pause-seconds 3 \
  --cart-search-fault --cart-db-fault --cart-response-loss \
  --output /tmp/martsplaza-endurance.json
```

Run separately from other isolated database suites. The search fault occurs at the cohort midpoint while all four buyers commit a cart update. After the cohort, the owned lock-blocked database write is interrupted and reconciled, then a committed write's response is dropped and reconciled before replay. The ordinary dependency recovery drills still run afterwards. No financial provider is activated and shared containers are never stopped.

## Resource observations

During the mixed cohort, a task samples only the probe-owned API process every 15 seconds, plus start/end snapshots. Fields are resident/peak resident KiB, thread count, elapsed time and private proxy writer-handle counts in PostgreSQL/Redis/Elasticsearch order. Writer handles are implementation observations, not a measurement of PostgreSQL pool capacity or managed service connections. Missing process values remain null, not zero. The sampler is canceled and awaited even if the workload fails, retaining final observations.

These measurements cannot prove absence of leaks, bound production memory or replace a longer representative endurance test. There are no invented RSS/SLO acceptance thresholds. The combined drill remains local engineering evidence; R-02 stays in progress for production workload/SLO agreement, longer representative endurance, broker saturation/fairness, managed failover, financial side effects, CDN/device and independent operational acceptance.

## Probe verification

The focused probe suites passed **54 tests in 14.53 seconds**. New checks reject invalid pacing (including NaN) before network activity and prove the resource sampler is not left running when a workload raises. Existing transport loss, rollback reconciliation, ownership, stale-edit, fault-isolation and bound checks remain active. Application code was unchanged.

## Confirmed queue-isolation gap

The topology review found one task queue in `api/infrastructure/jobs/topology.py`, with the generic worker task dispatching both domain handlers and external-effect runners in `api/infrastructure/worker.py`. The development Compose worker subscribes to that queue at concurrency 1. Prefetch 1 bounds prefetching but does not provide separate capacity for slow model/notification work and critical jobs. Independent queues/worker capacity and saturation/fairness validation remain actionable R-02 work; this endurance run does not close that criterion.

## Live result

The mixed cohort ran **322.367 seconds (5 minutes 22 seconds)**, completing 100 rounds per buyer, 400 accepted cart updates and 1,612 expected-status cohort requests. The four stale changed edits returned their required 409s; all other cohort responses were 200. Final private quantities and revision 100 were correct for each buyer. Cart-update p95 was 79.41 ms, private-read p95 52.97 ms, and mixed public-read p95 302.34 ms. Pacing makes these observations unsuitable for a saturation/capacity claim.

All combined fault scenarios passed: four verified cart writes during search interruption, recovery to search 200, the later lock-blocked write returning 503 with unchanged reconciliation and safe retry, and a committed response loss reconciled before an unchanged retry. The preceding 80 burst reads, ordinary final dependency drills and cleanup passed. The API was not restarted. The cohort and cart-specific fault checks reused existing sessions; the separate final Redis drill still exercises login.

There were **23 resource snapshots**. Sampled resident memory ranged from 194,500 to 201,792 KiB (about 190–197 MiB), starting at 200,756 KiB and ending at 194,500 KiB. Thread samples ranged from 8 to 15. The process high-water mark was 265,924 KiB at both start and end; these are observations, not proof of leak freedom.

Maximum sampled proxy writer-handle counts were `[10, 2, 0]` in PostgreSQL/Redis/Elasticsearch order. A zero sampled Elasticsearch handle count does not mean it was unused: these snapshots can miss short-lived query connections. Genuine text-search preflight and the 503-to-200 active fault separately demonstrate that search used its dependency.

Aggregate evidence: `r-02-endurance-result-2026-11-11.json`. Source snapshot: `r-02-endurance-source-2026-11-11.json`, against baseline Backend `a931e51`. Ruff, formatting, source-hash, tracker, coverage and whitespace checks passed. No unrelated application/browser suites were rerun for this probe-only change.

# R-02 local capacity and dependency recovery baseline

This is an engineering baseline, not production capacity certification or launch acceptance. R-02 remains in progress and R-01 remains a prerequisite.

## Reproduce

Start the isolated PostgreSQL, Redis and Elasticsearch dependencies described in the browser verification guide. Use the existing TEST_DB_*, TEST_REDIS_URL (database 15) and TEST_SEARCH_URL settings. Install Backend development dependencies, then run from Backend:

```sh
.venv/bin/python scripts/reliability_probe.py --requests 200 --concurrency 1 4 8 16 32 --output /tmp/martsplaza-capacity.json
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_reliability_probe.py -q
```

Run separately from other verification suites: they share the isolated database and Redis namespace. The probe refuses non-loopback dependencies and an occupied API port 8011. It seeds synthetic accounts/store/products, creates a search projection, launches its own API, and cleans up its owned records and process. No live financial, model or email providers are called. Reports contain aggregate timings/statuses and a synthetic cleanup run identifier, not authentication cookies or customer records.

The workload rotates public catalog, store, genuine text search and an authenticated cart read. Each concurrency level uses a bounded closed-loop workload; it is not a sustained arrival-rate test. The generator, TCP proxies and one API process share the same machine. Percentiles use nearest rank and exclude semaphore waiting time. Resource metadata and results are recorded in JSON.

Fault drills sever only connections through private loopback proxies for PostgreSQL, Redis and Elasticsearch. Each tested operation must return 503 during its fault and 200 after restoration, without an API restart. Shared containers and volumes are never stopped. The measured elapsed drill time is not a production RTO.

## Initial smoke result

The 40-request smoke at concurrency 1 and 4 passed, including all three 503-to-200 recovery drills and owned-fixture cleanup. A preliminary probe incorrectly used the SQL-backed unfiltered discovery feed to test Elasticsearch availability. The probe now requires a text query, nonempty fixture results and eventual consistency before injecting a search fault. No application behavior was changed to satisfy that probe.

## Remaining R-02 work

Agree representative launch workload, data volume and SLOs; test sustained traffic and write invariants; measure broker saturation, worker restart and missed-message recovery; exercise deployed CDN/SSR behavior, managed dependency failover, financial providers and operational recovery. Establish capacity headroom, deployment sizing, costs and independent operational acceptance before declaring R-02 complete.

A separate inactive legacy Redis example had its embedded password removed. This is source hygiene only; it does not purge Git history or establish whether that historical credential is active.

## Capacity result and authentication fix

The first 1,000-request run passed concurrency 1, 4 and 8, then stalled at concurrency 16 and failed the subsequent recovery drill. Session authentication performed synchronous SQLAlchemy work on the async event loop. Connection-pool waits could prevent other requests from completing and releasing connections. The fix keeps the async dependency contract but executes its synchronous authentication/CSRF/session-state work in Starlette’s worker pool. A regression test blocks authentication and requires the event loop to remain able to release it.

The identical rerun completed all 1,000 requests with HTTP 200 and no stage timeouts:

| Concurrency | Requests/s | Catalog p95 ms | Store p95 ms | Search p95 ms | Cart p95 ms |
| --- | --- | --- | --- | --- | --- |
| 1 | 17.06 | 113.45 | 10.80 | 216.17 | 15.94 |
| 4 | 22.91 | 440.55 | 48.18 | 733.54 | 73.75 |
| 8 | 17.87 | 1143.31 | 90.74 | 1808.50 | 136.89 |
| 16 | 17.60 | 2204.47 | 415.72 | 3048.97 | 380.09 |
| 32 | 20.85 | 2958.53 | 1460.83 | 2996.91 | 1921.58 |

All three post-load fault drills returned 503, then 200 on the first recovery attempt in the same API process. Cleanup succeeded. The cgroup CPU quota was 2 CPUs, memory limit 8 GiB; API peak resident memory was about 337 MiB. These small samples on shared hardware demonstrate bounded recovery and expose rising latency, not sustainable production throughput. No production latency target was assumed or relaxed.

Raw aggregate reports preserve both the failed and successful runs in `r-02-local-before-2026-11-11.json` and `r-02-local-after-2026-11-11.json`. The source snapshot hashes identify the final probe, regression test and authentication fix. The before report used the same probe workload with the authentication implementation from baseline a63e535.

## Verification

The focused probe, identity HTTP, browser session, guest conversation, discovery and guest cart suite passed: **64 tests in 17.54 seconds**. This includes the new event-loop liveness regression and real TCP disconnect/recovery test. New probe/test Ruff checks, tracker validation, release coverage validation and whitespace checks passed. Existing application behavior remains covered by the focused authentication/authorization cases; this slice did not rerun the entire release/browser suite.

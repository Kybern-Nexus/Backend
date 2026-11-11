# R-02 search interruption during active HTTP cart traffic

## What this tests

`--cart-search-fault` extends the four-buyer HTTP cohort with a synchronized midpoint interruption of only its private Elasticsearch TCP proxy. The same isolated API process, synthetic accounts, cookie sessions, CSRF tokens and private carts continue throughout.

At the midpoint, the probe waits for all four buyers, cuts search connections and requires a genuine store text query to return 503. Each buyer then browses the SQL-backed catalog and commits a cart update, with exact revision/selection/quantity read-back, while the search proxy is still offline. The proxy is restored only after all four verified writes finish. The same text query must recover to 200 before normal mixed browsing resumes. Final private-cart checks and the existing post-cohort dependency drills remain required.

The cohort deliberately uses catalog browsing instead of search during that one fault round. This asserts dependency isolation, not successful search during an outage or a new application fallback. Expected search unavailability must never excuse cart-write failures. The other rounds still rotate catalog, store and text search. Start/finish synchronization waits are bounded at ten seconds and the owned proxy is restored even if a buyer fails.

```sh
.venv/bin/python scripts/reliability_probe.py --requests 40 --concurrency 1 8 \
  --cart-rounds 100 --cart-search-fault \
  --output /tmp/martsplaza-active-search.json
```

Use initialized isolated loopback PostgreSQL, Redis and Elasticsearch, separately from other database verification suites. Only owned fixture data/processes/proxies are touched. No shared service container is stopped. The option requires at least four cart rounds and retains the maximum of 100. It is disabled by default.

## Probe validation

The focused probe suite passed **36 tests in 13.64 seconds**. Mock-transport cases exercise both ordinary and fault-enabled cohorts and must reject crossed carts, failed writes, replay mutations and stale-edit acceptance. An additional case makes writes fail only while search is offline: it must fail the cohort and still restore the proxy. Invalid fault configurations must be rejected before opening sockets.

This remains a short, small synthetic local workload, not an endurance/leak test, managed Elasticsearch failover or production capacity/SLO acceptance. Database interruption during uncertain writes, longer mixed traffic, broker saturation/fairness, real provider side-effect recovery, CDN/device and independent operations acceptance remain separate work. R-02 remains in progress.

## Live result

All four buyers completed 100 rounds each in **39.701 seconds**. Cohort traffic comprised **1,612 requests**: 400 accepted cart updates, 400 public reads, 804 private cart reads, four unchanged identical retries and four intentionally rejected stale changed edits (409). Every other cohort request returned 200. All final carts had their correct private selection/quantity and revision 100.

The active text-search check returned 503 while its proxy was offline. All **four buyers** completed an update plus exact read-back during that window. Search returned 200 on the first recovery attempt before mixed browsing resumed, without restarting the API or logging in again. The complete active drill took 0.562 seconds; it was a short connection interruption spanning those four writes, not a managed-service RTO test. The two explicit active-fault search requests are recorded separately from the 1,612 cohort requests.

Cart-update p95 was 100.85 ms, cart-read p95 73.42 ms, and mixed public-read p95 455.94 ms. These local observations are not SLO acceptance. The preceding 80 burst requests and all three post-cohort dependency drills passed; cleanup succeeded.

Aggregate result: `r-02-active-search-result-2026-11-11.json`. Source snapshot: `r-02-active-search-source-2026-11-11.json`, against Backend baseline `ece0962`. Application code was unchanged. Ruff, formatting, source-hash, tracker, release-map and whitespace validation passed. No unrelated application or browser suite was rerun for this probe-only change.

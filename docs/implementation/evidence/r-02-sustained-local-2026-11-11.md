# R-02 bounded fixed-arrival local baseline

## Workload and safety

The original capacity probe used closed-loop bursts. Its optional fixed-arrival mode now schedules requests independently of completions. It reports every offered arrival, launches, completions, skipped arrivals, generator lateness, per-route status counts and latency percentiles. When the client reaches its in-flight limit it skips an arrival visibly rather than building an unbounded queue. If the generator is more than one arrival interval late, it records a generator-late skip instead of creating a catch-up burst. Skips and failed requests make the result fail; they are never counted as successful traffic.

CLI limits are 300 seconds, 20 arrivals/second, 32 in-flight requests and 3,000 offered arrivals per invocation. Zero duration disables this mode. The original loopback-only dependencies, dedicated verification database/Redis namespace, owned API process, synthetic fixtures and cleanup restrictions remain enforced. Do not run concurrently with other isolated database suites.

```sh
.venv/bin/python scripts/reliability_probe.py \
  --requests 40 --concurrency 1 8 \
  --sustain-seconds 120 --arrival-rate 10 --sustain-concurrency 8 \
  --output /tmp/martsplaza-sustained.json
```

The command first executes two 40-request bursts, then offers 1,200 requests over two minutes, evenly rotating catalog, store, text search and authenticated cart reads. Afterwards it runs the PostgreSQL, Redis and Elasticsearch connection-fault drills against the same API process. The HTTP client timeout remains five seconds. Sustained latency measures launched request duration, while skipped arrivals and scheduling lag are reported separately. The JSON top-level generator label describes the legacy burst portion; the `sustained.mode` field identifies fixed-arrival scheduling.

This is a small synthetic dataset on shared local hardware, with co-located generator, proxies and API. It measures read traffic only, with one buyer session. It does not establish a production SLO, realistic merchant/buyer concurrency, an endurance/leak test, sustainable launch capacity, financial write invariants or broker saturation/fairness. Those remain open alongside managed-provider and operational acceptance.

## Probe verification

`MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_reliability_probe.py -q --tb=short` passed **19 tests in 1.83 seconds**. New checks reject excessive workloads before opening sockets, force slow responses to verify the in-flight bound and visible skipped-arrival accounting, and verify HTTP 503/transport failures cannot be reported as success. Ruff and formatting checks pass for the probe and test module.

## Measured result

All **1,200 offered arrivals launched and completed with HTTP 200**, with no skipped arrivals and no failed requests. The fixed-arrival window plus drain took 120.002 seconds, yielding 10.00 completed requests/second. Generator scheduling lag p95 was 2.32 ms. Each route received 300 requests:

| Route | p50 ms | p95 ms | p99 ms | Maximum ms |
| --- | --- | --- | --- | --- |
| Catalog | 68.72 | 177.50 | 298.39 | 392.96 |
| Store | 5.73 | 19.99 | 68.53 | 93.61 |
| Search | 132.04 | 302.28 | 408.63 | 498.37 |
| Cart | 11.38 | 25.22 | 66.81 | 137.00 |

The preceding 80 burst requests also passed. All three subsequent dependency drills returned 503 during their connection fault and 200 after restoration without restarting the API. Fixture cleanup succeeded. API peak resident memory was approximately 278 MiB; this final high-water observation is not evidence against memory leaks. The host cgroup allowed two CPUs and 8 GiB RAM.

Raw aggregate result: `r-02-sustained-result-2026-11-11.json`. Measured source hashes and baseline revision `f4f2dff`: `r-02-sustained-source-2026-11-11.json`. Application code was unchanged. The previous full Backend/broker suite passed 1,254 tests; this probe-only slice reran its 19 relevant tests and the real API workload, rather than rerunning unrelated application/browser suites.

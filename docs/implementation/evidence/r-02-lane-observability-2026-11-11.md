# R-02 outbox lane observability

Implemented a bounded aggregate PostgreSQL collector for all five publication lanes, using the shared routing predicates. It collects pending/published/dead counts and oldest eligible work in one grouped query. Future retries/work and dead records do not inflate due age. The query has a configurable transaction-local timeout; tests verify it does not leak to the next connection-pool user.

Collection success/freshness are explicit. Failed reads preserve last-good counts and timestamp and emit collection failure; initial failures do not manufacture an empty healthy backlog. Logs retain only the exception class. Legacy aggregate metrics now derive from the same snapshot. Per-lane labels have fixed lane/status cardinality and contain no business identity or private payload.

Added a Grafana dashboard, query-failure/stale-collection warnings, and freshness-gated lane-delay warnings. Last-success timestamp evaluation detects frozen/cached metrics; tests cover collection failure, a frozen healthy flag, and slower configured collection intervals. Warning thresholds remain engineering defaults, not production SLO acceptance.

Both SDK and collector privacy filters now preserve valid lane labels. The collector additionally strips unknown string/numeric lane values. A reusable local Docker probe exercises real OTLP HTTP to Prometheus export with synthetic canaries, without touching the existing collector process, real user records or live providers.

## Validation

- Broad isolated Backend/broker suite: **1,344 passed in 350.48 seconds**, before the final timestamp freshness/logging refinements.
- Focused real SQL/SDK/fairness/settings checks passed after those refinements; final count/time recorded below.
- Actual collector 0.137.0 pipeline probe passed: known lane preserved, unknown string and integer lanes removed, private datapoint/resource keys removed, owned collector removed.
- Prometheus `promtool` rule validation and the complete rule-test suite passed, including fresh backlog, failed collection, frozen timestamp and configured-interval cases.
- No real financial/model/email provider was activated. No frontend or managed monitoring deployment is inferred.

Reproduce application checks with the existing isolated environment and opt-in integration flag:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest \
  verification/test_outbox_monitoring.py verification/test_telemetry.py \
  verification/test_outbox_fairness.py verification/test_settings.py -q --tb=short
```

Full broker regression uses `scripts/run_local_broker_verification.py`; collector proof uses `scripts/verify_outbox_collector.py` as documented in the worker operations guide. Do not run shared database verification suites concurrently. The collector proof uses no database and cleans up only its own temporary container/config.

R-02 remains in progress for representative large-data query costs/saturation, production workload/SLO agreement, managed failover, live provider/CDN/device and independent operational acceptance. These measurements do not certify production capacity or complete R-01 prerequisites.

## Final candidate

Final focused checks: **60 passed in 2.89 seconds**, after last-success timestamp freshness and safe failure logging refinements. The complete Prometheus rule-test suite passed after those refinements, including frozen/cached metrics and configured-interval cases. Collector proof from the packaged CLI passed using the cached 0.137.0 image and confirmed owned-container cleanup. The full backend/broker run above passed before these small final telemetry/alert refinements; unrelated application/browser suites were not repeated afterwards.

Source snapshot: `r-02-lane-observability-source-2026-11-11.json`, based on Backend `466f8ea`. Collector proof: `r-02-lane-collector-proof-2026-11-11.json`. Compose expansion, new-module Ruff/import/format checks, source hashes, tracker, release-map, dashboard JSON and whitespace checks passed. The environment restarted during final validation; final focused/collector/alert results were retained or rerun after readiness returned.

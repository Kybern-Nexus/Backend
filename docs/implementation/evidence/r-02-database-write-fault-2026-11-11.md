# R-02 database connection interruption during a blocked HTTP cart write

## Scope

The optional `--cart-db-fault` drill follows the four-buyer mixed cohort. It uses a separate local PostgreSQL connection to lock only the owned synthetic buyer's existing cart row. It then submits a real authenticated HTTP cart update and polls `pg_blocking_pids` until PostgreSQL confirms a consumer is waiting on that exact lock holder. Only then does it sever the API's private database TCP proxy connections.

The interrupted request must return 503. The proxy is restored and the owned lock transaction rolled back/closed. The same authenticated buyer reads the cart and must see the exact pre-request state before any retry is allowed. The original command is then retried, must commit exactly one revision increment with the intended selection/quantity, and must remain unchanged on an identical replay and final read-back.

This proves rollback/reconciliation for a request interrupted while waiting for a cart lock. It does **not** inject a failure between actual row mutation and commit, or prove a real committed-but-response-lost transaction. An adversarial mock case separately verifies the probe refuses to blindly retry if reconciliation discovers the cart changed despite an error response. Payment/provider operations are not involved.

The lock helper refuses non-loopback or non-`backend_verify` targets, requires a synthetic buyer email and UUID, and checks the matching user/cart ownership in SQL. Its dedicated connection has bounded connect, lock, statement and idle-transaction timeouts. It never terminates a backend or stops PostgreSQL. All SQL values are bound parameters. Lock release, pending request cleanup and proxy restoration run on failure too. Credentials, account details and response bodies are not emitted into reports.

## Reproduce

With the existing isolated dependencies initialized, run from Backend, separately from other database verification suites:

```sh
.venv/bin/python scripts/reliability_probe.py --requests 40 --concurrency 1 8 \
  --cart-rounds 8 --cart-db-fault \
  --output /tmp/martsplaza-database-write.json
```

The flag is disabled by default and requires 4–100 cart rounds. The four-buyer cohort completes before this one-buyer blocked-write drill; it is not a claim that all four buyers continue writing through a database outage. The ordinary post-workload dependency drills remain enabled.

## Result

The real API/SQL run passed:

- PostgreSQL confirmed the write was blocked by the owned lock.
- Interrupted update returned **503**.
- Cart read recovered to **200 on the first attempt** with the exact pre-request state.
- Reconciled retry incremented the revision **once**; identical replay and final read were unchanged.
- The preceding 80 burst reads, 140 mixed-cohort HTTP requests and three subsequent dependency drills passed. Owned-fixture cleanup succeeded and the API process was not restarted.

The focused probe suites passed **45 tests in 13.78 seconds**, covering unsafe lock targets, invalid workload bounds, always-restored resources, unexpected response status, and the no-blind-retry rule when an error masks a mutation:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest \
  verification/test_reliability_probe.py verification/test_reliability_mixed.py \
  verification/test_reliability_database.py -q --tb=short
```

Aggregate result: `r-02-database-write-result-2026-11-11.json`. Source snapshot: `r-02-database-write-source-2026-11-11.json`, against Backend baseline `1c73370`. Application code was unchanged. Ruff, formatting, source-hash, tracker, coverage and whitespace checks passed.

R-02 remains in progress for longer endurance, commit/response-loss fault qualification, agreed production workload/SLOs, broker saturation/fairness, managed services, financial-provider recovery, CDN/device and independent operational acceptance.

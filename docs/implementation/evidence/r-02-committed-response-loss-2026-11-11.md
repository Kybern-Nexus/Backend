# R-02 committed cart update with a lost HTTP response

## Mechanism and scope

`--cart-response-loss` adds an owned loopback HTTP proxy for one synthetic cart update. It forwards only the expected cart PUT to the probe's real API on port 8011, with the existing browser cookies, CSRF token, origin and JSON body. Once the upstream API has committed and returned 200, the proxy closes the caller's connection without sending any HTTP response. The buyer therefore receives `RemoteProtocolError`, despite the saved mutation.

The probe requires upstream success, reads the cart through the ordinary API to reconcile the committed revision/selection/quantity, and only then retries the same absolute-quantity command with its original revision. That identical retry must return the unchanged saved cart. The total revision increase must be one.

This tests a genuine caller-visible connection loss after a real API commit. The proxy itself receives the upstream response; it does not simulate a database failure inside COMMIT or qualify financial-provider side effects. It is deliberately restricted to owned synthetic cart intent, not payment/order commands.

The proxy listens only on loopback, bounds incoming headers/body and I/O waits, and forwards only the expected method/path to the fixed owned API. It does not log cookies, tokens or response bodies. It closes its listener after the attempt. The existing isolated fixture cleanup remains required. Invalid workload flags are rejected before network activity.

```sh
.venv/bin/python scripts/reliability_probe.py --requests 40 --concurrency 1 8 \
  --cart-rounds 8 --cart-response-loss \
  --output /tmp/martsplaza-response-loss.json
```

Use initialized isolated local dependencies and run separately from other database verification suites. The flag is disabled by default and requires at least four cart rounds. The mixed cohort finishes before this one-buyer response-loss scenario; it is not a sustained multi-user outage test.

## Regression validation

The focused probe suites passed **50 tests in 13.77 seconds**. New local TCP checks confirm that the caller actually receives zero response bytes, that upstream 200 is required, that an upstream 503 cannot be called a committed success, and that a reconciled retry does not represent a second update. The transport tests use synthetic upstream responses; the live drill below separately uses the real API/database. Existing no-blind-retry, lock cleanup, target isolation, stale-edit and cohort negative checks remain active.

Application code was unchanged. Longer endurance, production workload/SLO agreement, managed failover, broker saturation/fairness, provider-side effects, CDN/device checks and independent operational acceptance remain open. R-02 stays in progress.

## Live result

The API returned upstream **200**, the proxy dropped the HTTP response, and the buyer's client received a connection error. Ordinary API reconciliation found the intended saved cart with exactly one revision increment. Retrying the same command returned that unchanged cart. The scenario passed without restarting the API or authenticating again. The preceding 80 burst reads, 140 mixed-cohort requests, all three later dependency recovery drills and fixture cleanup also passed.

Aggregate result: `r-02-response-loss-result-2026-11-11.json`. Source snapshot: `r-02-response-loss-source-2026-11-11.json`, against Backend baseline `a0595f1`. Ruff, formatting, source-hash, tracker, coverage and whitespace checks passed. No unrelated application/browser suites were rerun for this probe-only change.

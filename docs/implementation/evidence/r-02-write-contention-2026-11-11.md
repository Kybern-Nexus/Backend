# R-02 local stock/payment write contention

## Scope

These checks exercise real PostgreSQL transactions through the internal payment coordination boundary. Payment observations are explicitly synthetic trusted-adapter evidence. No public endpoint is enabled, no real payment is captured, and no financial-provider acceptance is inferred.

The tests add two synchronized contention scenarios (three parametrized cases) to `verification/test_payment_stock_coordination.py`:

- Sixteen independent orders for the same variant compete concurrently after capture, with either one or four units available. Exactly that many captures must allocate stock; every other capture must have a durable open refund-required recovery record. Stock reaches zero without negative stock or residual reservations. Recovery amounts must equal the sum of the unsuccessful captures. Each capture has one funding journal, only allocated sales have sale-allocation journals, and every journal is sealed and balanced with its declared amount matching the positive entry total.
- Thirty-two notifications with distinct event IDs describe one captured charge. Two synchronized waves of sixteen transactions must all observe confirmation, while stock decreases once, exactly one stock allocation and one funding/sale-allocation journal pair exist, no recovery is created, and all thirty-two notification receipts remain durably recorded. Delivery is at least once; committed economic effects are deduplicated.

Each thread creates its own database session after crossing a start barrier. Test-only lock and statement timeouts bound database waits; production settings are unchanged. All reads/counts are scoped to fixture orders and attempts. Existing synthetic fixture teardown removes the records. This is contention testing with one synthetic buyer/store, not multi-user API capacity, sustained write throughput or production pool sizing.

## Reproduce

Run from Backend with isolated PostgreSQL and Redis dependencies initialized, separately from other database verification runs:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest \
  verification/test_payment_stock_coordination.py \
  verification/test_checkout_orders.py \
  verification/test_stock_reservations.py \
  verification/test_marketplace_cart.py \
  verification/test_commerce_ledger.py -q --tb=short
```

No real provider, email or model access is required. The shared verification configuration refuses production database/Redis targets and blocks external provider requests.

## Remaining work

The local transaction checks supplement the fixed-arrival read baseline. Representative multi-user HTTP writes, a longer mixed-workload endurance run, agreed production workload/SLOs, broker saturation/fairness, managed failover, financial-provider side-effect recovery and independent operations acceptance remain open. R-02 stays in progress and R-01 remains a prerequisite.

## Result

Focused payment/stock coordination suite: **32 passed in 15.88 seconds**. Final related regression suite from the command above: **126 passed in 32.79 seconds**. This includes both inventory levels and the duplicate notification burst, with actual PostgreSQL contention. There were no failed transactions or weakened existing assertions. Application code was unchanged. Source snapshot `r-02-write-source-2026-11-11.json` records the test module hash against Backend baseline `689da63`.

Import-order, formatting, source-hash, tracker, release-map and whitespace checks passed. Three pre-existing SIM117 suggestions in older tests remain; no new lint diagnostics were introduced. This slice did not rerun unrelated frontend/browser or broker suites.

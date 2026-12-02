# Shipbubble resume check

Recorded 2 December 2026, after Payluk pushes: Backend `e7dae0f`, Frontend
`e861d26`, both on development. This slice changes documentation/tracking only;
no Shipbubble runtime behavior, provider setting or financial operation changed.

## Executed verification

**52 passed, no skips or failures** against real isolated PostgreSQL/Redis and
synthetic provider transport. The suites exercise booking submission/recovery,
canonical tracking and signed callback handling, checkout quotes and the paid
order-to-parcel bridge after the shared Payluk/receipt changes.

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_shipping_booking.py verification/test_shipping_tracking.py verification/test_shipbubble_checkout_rates.py verification/test_shipbubble_order_bridge.py --tb=short
```

Tests block actual provider HTTP. There was no fresh provider simulator run,
EC2 inspection, courier dispatch, wallet funding or actual carrier delivery in
this recheck. Local passing tests do not convert E-T02-010 into a passing actual
callback acceptance result.

## Corrections to current documentation

The receiver and sandbox bookings already exist. The provider-origin callback
problem is the recorded missing x-ship-signature header, not a missing HTTPS URL.
The old creation-fee/list-summary comparison is also resolved; the original wallet
receipt remains authoritative and complete contradictory charges still require
review. Those stale statements were corrected without relaxing any guard.

## Remaining acceptance

- Obtain a signed provider-origin event and verify durable receipt, known booking
  correlation and canonical tracking application. The independently signed probe
  is not provider-origin evidence. Keep missing/invalid signatures rejected.
- Confirm actual live route/service availability, prepaid wallet funding and
  physical collection/delivery with the logistics partner.
- Validate carrier cancellation/return operations and cost reconciliation where
  labels already exist. These are operational/provider acceptance items, not a
  reason to invent another booking or bill an already-paid buyer more.

Canonical polling remains the implemented recovery path when callbacks are
missing. Test/live use the same application services with configured keys and
endpoints. T-02 is not marked universally verified by this regression check.

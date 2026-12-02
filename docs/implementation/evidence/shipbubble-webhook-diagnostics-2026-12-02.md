# Shipbubble callback diagnostics and retry

Recorded 2 December 2026. Backend base `e7dae0f` plus operator-report/documentation
working tree; Frontend `e861d26` unchanged. No new booking, wallet funding or
physical dispatch was initiated. Existing isolated sandbox scenario records and
private credentials were reused without exposing them or changing dashboard URLs.

## Actual read and simulator observations

- Existing acceptance scenario: two retained verified labels, original total
  87,380 kobo (₦873.80), each 43,690 kobo; local payment evidence remains synthetic.
- Development API `/docs`: HTTP 200. This is reachability, not callback acceptance.
- `verification.shipbubble_acceptance simulate`: two new acknowledged sends,
  “Webhook sent successfully”; completed 06:35:51 UTC, 2 December. Subsequent
  owner-provided EC2 logs establish eight missing-signature/HTTP 401 requests,
  including three retry pairs. See E-T02-013 for the exact receiver evidence;
  successful provider-authenticated intake still has not been established.
- Official webhook/simulator documentation fetched successfully today. The current
  contract still specifies x-ship-signature/HMAC-SHA512/API key; no sandbox signing
  exemption is documented. Existing authentication remains enforced.
- The updated report was executed against the isolated local acceptance database
  and returned server UTC plus an empty intake list. This database is not the EC2
  callback target; that result is not evidence that the remote delivery failed.

## Implemented operator improvement

The existing read-only CLI now reports all-retained intake state counts, duplicate
counts and latest received/seen timestamps, scoped to the current provider account,
plus server UTC. Existing summary keys remain available. This prevents expired
query windows or coalesced duplicate bodies from being mistaken for no callbacks.
It performs no provider I/O and exports no credentials, contacts or shipment IDs.
Rejected unauthenticated requests remain absent from intake; logs distinguish them.

## Local verification

**56 passed, zero skipped/failed** with real isolated PostgreSQL/Redis and synthetic
provider I/O. New checks verify empty results, old intakes, recent duplicate
visibility, no other-account leakage, no private-reference leakage and no database
access when disabled. Existing callback authentication, booking/checkout/bridge
and canonical recovery checks remain unchanged.

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_shipping_tracking.py verification/test_shipping_booking.py verification/test_shipbubble_checkout_rates.py verification/test_shipbubble_order_bridge.py --tb=short
```

Application security Ruff, diff checks, generated tracker and release coverage
validation passed. No new schema or environment variable was required. No deployed
EC2 code was modified during this work. Instructions distinguish the existing log
check from the enhanced CLI, which requires deploying this new code.

## Still pending

E-T02-010 is not replaced or marked passed by this retry. New owner-provided EC2
logs now confirm the same missing-signature rejection on 2 December; E-T02-013
records that failed provider callback acceptance separately from local passing
verification. See the [acceptance instructions and prepared
support message](../../commerce/shipbubble-webhook-acceptance.md). No support
message was sent. Live serviceability, physical delivery and cancellation/return
operational acceptance remain the existing separate DEC-03 work.

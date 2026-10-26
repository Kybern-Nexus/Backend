# C-02 reservation foundation — 2026-10-26

Historical intermediate evidence. Current scope and final verification supersede
this slice in [C-02 local completion](c-02-local-completion.md).

Started after C-01 was committed and pushed: Backend 0a91fea, Frontend 381eab7.
Frontend remains unchanged at that checkpoint. Current backend changes are local.
Contracts and remaining scope are documented in
[stock reservation foundation](../../commerce/stock-reservation-foundation.md).

New internal primitives preserve exact base quantities and use a stable lock
order for reserve/release/expiry. Default payment policy refuses early holds.
Agreement-policy accepted records are seeded only in verification: the public
summary/acceptance block remains in place. No checkout/payment/paid-fulfilment
behavior is silently enabled by this slice.

Focused PostgreSQL tests cover last-unit competition, concurrent identical
requests, release/expiry races, counter/audit rollback, restart-safe and bounded
expiry, contended-row skipping, unchanged price validity, variant/conversion
changes, immutable state/audit and merchant stock-deduction protection. Real SDK
telemetry accepts only the finite stock.reservation operation and does not export
private payload canaries. Migration head is c02a20261026a.

## Verification

- Focused reservation and real-SDK telemetry: **24 passed in 3.62s**
  (13 reservation integration checks, 11 telemetry checks).
- Disposable migration: fresh/empty roundtrip, immutable identity/quantity/audit,
  terminal lifecycle guard, populated downgrade refusal and permitted parent
  cleanup passed. The earlier agreement graph survives the empty rollback.
- Full isolated backend/broker regression: **595 passed in 92.35s**.
- Changed-runtime/test/script Ruff F, whitespace and source/credential-pattern
  checks passed. Compose ports remain identical to pushed C-01; sweep settings
  reach API, worker and dispatcher. Schema head: c02a20261026a.
- Exact local source/document hashes are in c-02-reservation-source-snapshot.json.
  Only isolated/disposable databases were migrated. Existing application images
  remain running unchanged; this new core has not been deployed or pushed.
- No new UI/API activation; C-01's pushed browser/build evidence remains relevant.
  A new browser reservation flow is required at the integration step, rather than
  claiming these internal tests prove public acceptance.

# Durable Payluk order binding — 2026-11-14

## Implemented internal boundary

Migration `c02f20261114a` adds `payluk_order_bindings`. A persisted payment attempt
can have one binding; a test merchant's escrow can belong to only one attempt.
The row references both PostgreSQL-owned, consented customer mappings and retains
an encrypted context with authenticated encryption bound to the row and scope.
The context digest covers the complete order snapshot, financial terms, quote,
checkout reference and parties. A keyed credential fingerprint prevents silently
reusing another account/key's mapping. No token is exposed in browser DTOs.

`bind_attempt` obtains the buyer/order/payment locks, checks an existing Payluk
attempt and verified customer ownership/profiles, and compares a canonical
seller-scoped, unfunded escrow with exact quote amounts and its backend-generated
purpose (product/store names from the immutable snapshot). New bindings also
require the matching committed create response and command digest (E-C02-011).
A repeat returns the same context; a different escrow or changed context is rejected. The caller must commit
before dispatching a checkout session. No provider request occurs in this method.

`load_expected` reconstructs the capture validator's input from stored provenance
and current database records. It detects profile/ownership/quote/order/key changes
or ciphertext tampering. It can read an existing binding after expiry for recovery;
this does not authorize a late payment. Cross-buyer access is refused by the
existing owned-order boundary. Database foreign keys prevent deleting a referenced
attempt or customer mapping; populated provenance blocks migration downgrade.

## Explicit limitations

- This is an **internal staging boundary**, not an HTTP checkout endpoint or
  financial execution adapter. No route or worker invokes it automatically.
- Only **single-line orders** with explicit zero tax allocations are supported by
  this first boundary. Quotes must already contain authoritative fee/tax facts;
  the binding never guesses zero taxes or fees for a real sale.
- Multi-line orders are rejected. Independently refundable items must not be
  silently pooled into one escrow. Multi-escrow session/transaction semantics and
  partial-quantity refund capabilities still require partner acceptance.
- Single-line binding support does not prove partial-quantity refunds or release
  controls work. Those capabilities remain gated for every order.
- Checkout-session submission fences and uncertainty recovery are now implemented
  internally (E-C02-010). Shared account request budgeting, provider escrow-create
  fences and conversion into the payment coordinator remain incomplete.
- No application order is marked paid, no stock or ledger is changed, and no
  receipt/dispute/refund/withdrawal policy is relaxed by adding this table.

## Validation

E-C02-009 records 140 focused real PostgreSQL/capture/stock-coordination checks and
583 nonintegration/nonbroker regressions. Tests cover encrypted idempotent loads,
concurrent binds, wrong buyer/party/amount/status, immutable order/quote guards,
profile/scope changes, changed escrow replay, duplicate escrow constraints,
recovery reads and populated downgrade/deletion guards. The disposable migration
harness covers fresh upgrade through c02f and empty downgrade/re-upgrade.

Only the isolated verification database was upgraded in the cloud during this
slice. Local development needs the new migration after pulling/rebuilding. Keep
Payluk's approved test callback/settings while doing further provider tests; no
additional provider operation was performed for these tests.

## Next

Continue from [internal session dispatch/recovery](payluk-session-dispatch.md) to
safe escrow creation and budgeted capture collection using
this stored context, then the verified-evidence-to-payment/stock/ledger bridge.
Complete provider financial-policy acceptance and approved consent/checkout UI
before enabling application payments. C-02 remains implemented, not verified.

New escrow creation is additionally restricted to zero delivery charge pending
accepted additional-fee semantics; see [current creation limits](payluk-escrow-dispatch.md).

# C-02 reservation foundation (historical slice)

**Superseded scope:** public acceptance, owned checkout credit, cancellation,
payment consumption and recovery are now integrated. See
[payment and stock coordination](payment-stock-coordination.md). The text below
records the earlier internal-only milestone, not the current runtime gate.

C-01 was pushed to Backend development `0a91fea` and Frontend development
`381eab7` before this new C-02 slice. The C-02 code is local follow-up work.

This slice provides database-only reservation, release and expiry primitives.
There is no new public endpoint, buyer activation flag, payment attempt or paid
success path. P-03 summary/acceptance still explicitly blocks
`agreement_reservation`. The default `payment` policy remains stock-unsecured
before authoritative payment. Existing unpaid orders do not acquire a hold.

`reserve_agreement` derives the buyer, store, product, variant, selling unit,
quantity and duration from an immutable accepted agreement and its negotiation.
It rejects payment-secured policy, unavailable participants, expired agreements,
changed conversions/variant attributes and insufficient unreserved capacity.
Only the explicit agreement-reservation policy may enter this internal primitive.
Integration tests seed accepted reservation-policy records because public
acceptance remains gated; those fixtures are not a runtime bypass.

One agreement has at most one reservation. Concurrent retries return that same
record without extending expiry, reserving twice or reviving a terminal hold.
Reservation expiry is the earlier of the agreed duration and the agreement's
price deadline. Releasing a hold does not invalidate the still-valid agreed price.
It also does not promise the stock will remain available for a later payment.

Stock changes follow product → variant → reservation locks. Creation increments
only `reserved_base`; release/expiry decrements it once. `on_hand_base` does not
change. Versions advance and the existing database projection triggers request
search updates. Catalog unreserved-stock checks consequently protect held
capacity against merchant external sales/damage/corrections as well as competing
holds. An inconsistent counter fails the transaction; it is never clamped.

The reservation record's quantity/identity/deadline is immutable. Only active →
released/expired transitions are allowed. Separate created/released/expired
history records are append-only, unique per transition and record the exact
reserved balance. Deliberate parent cleanup cascades history. Populated migration
rollback is refused, including terminal history, until an operator has reconciled
and exported the records. No paid-stock consumption or financial ledger entry is
represented by these events.

The dispatcher scans persisted expiry timestamps after restart. A bounded batch
uses nonblocking product/variant/reservation locks in the same order as other
mutations. Contended rows are retried on a later sweep; conservative held capacity
is never made available by guessing. Defaults are 30 seconds and 100 candidates,
configurable through `STOCK_RESERVATION_SWEEP_SECONDS` (1–3600) and
`STOCK_RESERVATION_BATCH_SIZE` (1–1000), with matching `MP_…` Compose variables.
The state/expiry index supports this scan. Until release commits, an expired hold
can temporarily reduce displayed capacity; it cannot oversell stock. A replay
reports `stock_secured=false` once its deadline has passed.

## Remaining C-02 work

1. Integrate reservation creation atomically with P-03 agreement acceptance and
   signed summary/offer views, then validate ownership, idempotence, agreement and
   reservation clocks through the browser before enabling that merchant option.
2. Integrate owned order cancellation/expiry with applicable holds. C-01 unpaid
   orders still have no reservations, so current cancellation behavior is intact.
3. Implement stock consumption and durable payment attempt/uncertainty state,
   authenticated out-of-order provider confirmation, late-payment recovery and
   required refund/reconciliation according to verified partner capabilities.
4. Prove end-to-end payment/reservation races and crash recovery in the approved
   provider sandbox. Payluk/GIGL activation and provider capabilities remain
   user-deferred; no financial success or refund capability is assumed here.

C-02 remains in progress. This foundation does not complete its three acceptance
criteria or waive its live integration dependencies. Separate paid financial and
fulfilment modules retain their tracker scope.

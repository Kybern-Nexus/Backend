# Private financial terms for checkout reviews

A newly prepared checkout review atomically creates one private
`CheckoutFinancialTerms` record. It freezes the review-time facts needed for later
financial/order work without enabling payments or changing the buyer response.
The policy is `checkout-financial-review-v1`.

## Captured facts

- Immutable review fingerprint and policy/evaluation time.
- Stable line keys, exact quantities, agreed pre-promotion merchandise amounts,
  actual merchandise paid and commission estimates.
- The merchant's recorded launch-benefit status at review time. Unknown activation
  history/eligibility remains an unknown estimate, not a guessed charge or waiver.
- Explicit current promotion state: **not applied**. No promotion authoring API
  exists yet; the allocation helpers are not a completed promotion feature.
- Known fulfilment fee and the previously implemented delivery allocation.
- Provider charges, taxes, seller net, payable total and commission-lock time
  remain **unknown/null**. No unverified provider cost is replaced with zero.

The private record is not returned through buyer checkout/cart APIs. It contains
no waitlist email, source evidence or digest and avoids duplicating recipient
addresses. Its review fingerprint binds it to the original buyer review. Historical
reviews remain readable without financial-record backfill or guessed merchant
history. Replays return the existing review and do not create another estimate.

## Authority and lifecycle

These are estimates at **review time**, not commission locked at payment. Future
paid-order finalization must revalidate selections and evaluate the commission
waiver at authoritative payment confirmation, with idempotent commands and the
stock/payment protocol. It must use agreed pre-promotion prices, actual discounts
and confirmed provider/tax facts. A stale review estimate cannot authorize money
movement, preserve an expired waiver or bypass unknown eligibility.

Database triggers reject direct changes/deletion of the private terms. An
explicit deletion of the parent nonpayable review cascades for the eventual
retention workflow; this is not permission to delete paid-order or ledger history.
Migration `c01e20261026e` follows `c01d20261026d`, creates no historical records and
refuses populated rollback until facts are exported. No new external service,
provider configuration or credential is needed.

## Remaining engineering

Promotion authoring/eligibility, authoritative fee quotes, immutable paid-order
snapshots, payment-time commission locking, durable order creation, C-02 stock
coordination and refund/ledger workflows are not complete. Provider activation
remains deferred at the user's request. The owning tracker/evidence describes
this slice as private financial-review persistence, not completion of C-01.

C-01 now copies these private review estimates into a durable unpaid order in the
same transaction as selected-store cart removal. Their authority remains
`review_only`; no field is promoted to final payable terms. See
[unpaid order contracts](unpaid-checkout-orders.md) for lifecycle, retention and
the deferred payment-time authority boundary.

# T-04 pre-dispatch cancellation first-slice evidence

Recorded 2026-10-28 on top of Backend `d12d7b6` and Frontend `a842c8f`.
Exact changed-source hashes accompany this record. T-04 remains in progress;
none of its aggregate acceptance criteria are claimed complete.

## Implemented boundary

Buyer-owned paid-item quantities, immediate cancellation or the original 24-hour
seller-response wait, early buyer cancellation, durable expiry, canonical retry,
immutable request/selection/decision audit and order-locked fulfilment pause.
Merchant order details and attention queues show the exact request. Buyer order
status no longer infers completion from payment or handover alone. Money,
inventory and provider execution remain unchanged; refund status is pending.
The UI explains the current whole-shipment pause and unavailable revised deals.

## Validation

- Isolated PostgreSQL migration upgrade to `t04a20261028a`, empty rollback to
  `t03g20261028g`, then upgrade with final scope/immutability/deadline guards:
  passed. Populated rollback explicitly refuses to discard cancellation history;
  direct database audit/clock/quantity ownership guards are exercised below.
- Focused cancellation, fulfilment, lifecycle and guarded item-release suite:
  **74 passed**. Includes both outcomes of cancellation-versus-dispatch, concurrent
  overlapping quantities, canonical replay, whole physical count conversion,
  original-clock expiry/duplicate handling, payment recovery, cross-owner scope,
  immutable audit rows, direct SQL quantity guards and unchanged stock/ledger.
- Production Next.js webpack build with TypeScript and 36 routes: passed.
- Changed frontend ESLint/TypeScript, changed backend Ruff and whitespace: passed.
- Real-API browser flow and three catalog/conversation/fulfilment setup journeys:
  **4 passed in 56.7s**. Actual partial request, committed-response loss and identical
  retry, merchant awareness, paused physical fulfilment, buyer early cancellation,
  pending-not-refunded state, unchanged actual proceeds, CSRF403 and foreign-owner404
  boundaries, plus 320/390/1440-pixel widths pass.

The first browser setup attempt hit Elasticsearch's development disk watermark;
cluster allocation explained the resource block. Removed only regenerable Next
standalone build output and Node compile cache, then retried allocation. No
application data, service volumes, ports, watermark policy or private settings
were changed. The succeeding browser check used the built production server.
Only synthetic local accounts/payment observations were used. No external payment,
refund, bank transfer or notification was sent.

## Remaining work

See [the explicit scope and remainder](../../commerce/item-cancellation.md).
Revised-deal acceptance, formal disputes/evidence, conversation linkage, human
support/escalation/review clocks and complete release quantity coverage remain
unfinished T-04 work. E-05 delivers notifications, T-05 executes verified refunds
and stock outcomes, E-04 supplies actual staff authority, and financial-provider
activation remains user-deferred. The initial cancellation slice does not enable
withdrawals or claim live financial acceptance.

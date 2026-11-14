# Payluk collection evidence and order binding

## Confirmed staging progress — 2026-11-14

The owner reported local intake `verified` / verification `verified` for the new
signed `escrow.created` event, while the earlier discovery record remained
`review` with no verification job. This is owner-supplied local execution evidence,
not a cloud-side observation of their database. It confirms signed intake and
canonical worker verification for escrow creation, **not payment capture**.
The public temporary callback is reachable from the owner's machine; this cloud
workspace cannot directly access that tunnel.

A separate synthetic ₦1,000 Test Bank payment already passed provider collection
and independent funded-escrow reads (E-C02-005). It was not an application order.
The provider's bank transfer reference differs from the checkout reference.
The scoped buyer history contains the **checkout reference supplied at session
creation**, which is the reference used for binding an application attempt.

## New read-only capture evidence boundary

`api/infrastructure/payluk_capture.py` validates two canonical reads:

1. Read the bound escrow with the **seller customer's** authentication scope and
   require `isSeller=true`, the exact escrow ID/token, standard single-quantity
   settlement, seller-paid fees, quoted merchandise, delivery and provider fee.
2. Read the payment using the bound attempt's **checkout reference**, with the
   **buyer customer's** authentication scope. Require exactly one transaction,
   escrow/debit/success/NGN, matching escrow token, exact payable amount and zero
   buyer fee under the seller-pays policy. Optional party, merchant and environment
   fields must agree whenever the provider supplies them.
3. Require a consistent funded status/state and authoritative Unix-second
   `paidAt`. Account for the provider timestamp's second precision; reject funding
   before attempt creation or beyond bounded clock skew. Late results remain
   evidence for the existing order-expiry/refund-recovery protocol.

The binding input uses private backend identifiers and exact integer kobo.
Provider identifiers, amounts and dates are excluded from evidence repr/logging.
Ambiguous, unpaid, reversed, refunded or split results require reconciliation;
no browser callback, webhook signature, matching amount or balance alone is proof.

The returned `CaptureEvidence` is intentionally **not** `TrustedObservation`.
No route/worker calls this collector, no stock/ledger mutation follows, and no
financial policy flag has been enabled by introducing this module.

## Remaining application bridge

- Durable single-line attempt/order/customer-to-escrow binding is now implemented
  with credential scope, quote provenance and encrypted references (E-C02-009).
  See [scope and limitations](payluk-order-binding.md). It is not an HTTP route;
  multi-line/item isolation still needs accepted partner semantics.
- Implement the quote/escrow/session dispatch fence and shared account API budget
  for collection reads, including timeout and crash recovery.
- Revalidate durable ownership, quote identity and exact fees/taxes before converting
  verified evidence into the existing payment coordinator's trusted observation.
- Exercise last-unit races, delayed capture, duplicate/reversed/out-of-order events,
  compensating refunds and ledger idempotency through that actual bridge.
- Connect approved consent/checkout UI; complete acceptance of commission/waiver,
  refund, item/quantity, delivery and receipt-controlled release policies.

These are incomplete; the successful receiver and validator do not enable payments
for application orders. Do not fund another escrow merely to test the validator.

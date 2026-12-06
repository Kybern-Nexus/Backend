# T-03 receipt confirmation and release-review foundation

Current policy: [6 December delivery review amendment](carrier-delivery-receipt-policy.md).
Earlier handover-only delivery restrictions and three-day Payluk release guidance
below are historical where they conflict with that amendment.

First implementation slice, 2026-10-27. T-03 remains in progress: this does not
activate partner release, earned commission, bank payouts or withdrawals.

## Receipt facts

The owning buyer can `POST /api/v1/commerce/orders/{order_id}/receipt` with a
client nonce and named UI selections represented internally by paid ledger item
references and exact positive decimal quantities. Confirm only after physically
receiving and checking those goods. Verification of physical handover and
satisfactory receipt are separate facts. A receipt may cover selected items or
part of a measured quantity; cumulative confirmations cannot exceed the purchase.
Counted goods must represent a whole number of physical base items, using the
product's immutable quantity kind and frozen paid base conversion. Unknown product
measurement terms cannot authorize a custom partial confirmation.
The UI selects each named line's remaining quantity; custom partial quantities
are currently an API capability, not a new unsupported UI flow.

The order lock serializes receipt commands, handover and recovery/cancellation.
The service revalidates owned paid scope, verified handover, exact immutable item
membership, remaining quantities and monotonic receipt time. Nonces fingerprint
canonical sorted selections; identical uncertain retries return the same receipt,
changed commands reject. No caller can supply a release flag, store override,
confirmation time, KYC status or provider approval.

`t03a20261027a` stores immutable receipt headers/quantities and blocked review
facts. Database guards additionally enforce owned handover scope, monotonic
receipt timestamps and cumulative quantity limits. Receipt deletion/update and
populated rollback refuse; administrative parent cleanup retains the established
cascade convention. Only isolated/disposable databases are migrated during work.

## Durable deadline review

Every verified handover atomically schedules an ID-only persisted deadline at
handover plus three elapsed 24-hour days. A unique handover key prevents duplicate
schedules. Migration backfills genuine historical handovers at their original due
time; it never restarts the clock from deployment. The existing outbox pump,
RabbitMQ/Celery allowlist and inbox receipts dispatch `commerce.release.review`.

The database-only handler locks the order and rechecks the exact handover and due
time. Missing/deleted orders are harmless. Early execution refuses. Receipt
confirmation also triggers its own immediate review in the same transaction.
Each source records at most one immutable review; queue delivery/replay cannot
repeat a financial effect. Bounded telemetry names are `receipt.confirm` and
`receipt.review`; envelopes carry UUID references, never product text or money.

## Financial boundary and remaining T-03 work

All reviews currently record `dispute_workflow_unavailable` and
`custody_provider_unavailable`, plus current recovery/cancellation blockers where
applicable. Missing dispute integration is never interpreted as no dispute.
`release_enabled=false` remains explicit in buyer output. Recording receipt or
reaching a deadline does not move seller-held proceeds, recognize commission,
complete an order, refund payment or make funds withdrawable. A buyer may still
raise an issue through the owning dispute workflow once implemented.

Next slices must supply authoritative item/quantity dispute/refund coverage,
partner-confirmed release authority and conserved accounting transitions. Payouts
also need trusted KYC and bank-verification facts, atomic available-proceeds
reservations, provider-neutral requests/idempotency, timeout lookup and
reversal/reconciliation. No authoritative KYC/bank facts exist in the current new
modules; email verification is not KYC. Legacy wallet payout shortcuts are not
reused. DEC-01 provider activation remains explicitly deferred by the user.

## UI and validation

The approved buyer-order card uses named item checkboxes, ordered/confirmed/
remaining quantities, explicit satisfactory-receipt acknowledgement, private
cookie/CSRF transport and stable command IDs. It refetches server facts after
success or uncertainty and never shows optimistic money release. Technical
blocker codes stay in transport; product copy says payment release is pending.
No receipt card is fabricated for an unfunded order without paid-item records.

See the linked implementation evidence and tracker for exact current test results
and outstanding acceptance. Synthetic scheduled work is cleaned only within each
isolated buyer/order test scope; runtime evidence is never purged by those helpers.

The subsequent local [payout core](payout-orchestration.md) now supplies trusted
eligibility, exact reservations and lookup-first execution contracts. Live financial
release/withdrawals and complete provider acceptance remain unavailable.


## Local completion follow-up

Buyers can now enter an exact partial received quantity for each named selected
line. Changing a selection/quantity requires a new acknowledgment; the server
retains physical whole-item and paid-scope protections. A successful partial
confirmation refreshes remaining quantities rather than marking the whole item
received. The real-API browser flow verifies two 0.25 kg confirmations for a
0.5 kg order and confirms no release is fabricated from those acknowledgments.

Original-clock 24/48-hour reminder jobs now record immutable notification intents.
Completed, blocked or expired orders are suppressed. E-05 must revalidate current
receipt/dispute state before actual delivery; neither these records nor their
workflow counters imply a notification was sent. See the completion matrix and
financial observability runbook for the remaining delivery/activation boundary.

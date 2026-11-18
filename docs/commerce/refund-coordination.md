# T-05 refund coordination — provider-independent implementation

Live financial and carrier adapters remain disabled. Synthetic integration
evidence does not establish Payluk or GIGL compatibility or payment authority.

## Updated destination — 18 November 2026

Approved refunds now credit a provider-held buyer wallet. Bank withdrawal is a
separate buyer action with a ₦1,000 bank-net minimum and a dynamically quoted,
explicitly accepted withdrawal fee. Small confirmed refunds can remain in the
wallet; bank details are not a prerequisite for wallet credit. Full refund
completion requires the entire approved wallet entitlement to be credited;
shortfalls remain pending. See `docs/product/launch-commercial-policy.md`.

The existing implementation below is the earlier bank-settlement-based flow and
local confirmation work. Payluk now uses the separate
[buyer wallet module](payluk-buyer-wallet.md), with its own credit proof,
accounting and withdrawal evidence. Historical bank tests alone do not certify
the wallet flow or actual Payluk bank receipt.

## Approved policy

Change-of-mind returns default to off. When enabled, the default is seven days
after verified receipt, unused/unopened goods and buyer-paid return shipping.
Opened food and perishable food are excluded. Fault remedies remain protected.
Merchants can edit future terms; checkout freezes the original policy per order.

Paid cancellations before dispatch refund the cancelled quantities' proportional
prepaid delivery. Non-refundable booking/provider charges remain seller costs.
Seller-fault refunds include the proportional original delivery share;
change-of-mind refunds retain original delivery. Partial refunds use actual paid
amounts and exact quantities. Commission reverses proportionally from the agreed
pre-promotion commission basis, including any frozen waiver.

## Implemented locally

- Immutable merchant policy revisions and purchase snapshots, food eligibility,
  human-reviewed return corrections and preserved physical receipt facts.
- Buyer-owned bank-name resolution, authenticated encryption bound to order and
  beneficiary, explicit confirmation, short validity, recent authentication,
  rate/retry limits and masked account responses. Merchants cannot read accounts.
- Partner-profile-selected bank/refund adapters; no public endpoint accepts
  funding quotes, bank credit claims or provider result objects.
- Exact funded refund plans and reservations. Verified quotes must account for
  principal, commission, tax, delivery and disclosed seller-paid provider fees.
  No bank payment is claimed when a refund is merely agreed or queued.
- Durable submission fences before external I/O. Uncertainty looks up the
  original reference; it never blindly resubmits. Duplicate provider evidence is
  idempotent; contradictory results require review. Confirmed bank payments and
  retired quantities remain recorded after a later discrepancy.
- Verified bank settlement, immutable quantity outcomes, balanced journals,
  release rebasing and explicit stock assessment. Cancellation stock processing
  is a separate durable job; inventory failure cannot erase a paid refund.
- Merchant settings and buyer/merchant order panels consume actual endpoints;
  private funding/earnings basis is filtered from buyer responses. Stock defaults
  to staying unavailable unless explicitly assessed as safe and resalable.

## Completion boundary

The former local gaps are implemented: final packing/handover fencing, verified
reconciliation controls, settled-order classification, and bank/stock UI flows
through the actual API with an isolated synthetic adapter. Deadline-based whole-
order cancellations now enter the same exact item refund pipeline, including
repair of authenticated legacy intents. Cancelled or refunded quantities cannot
be reused in another claim. An original cancellation replaced by an accepted
revised deal remains history and never becomes another refund instruction.

See [the full contract and external acceptance gates](t05-provider-independent-completion.md).
Current completion validation is recorded in
[the completion report](../implementation/evidence/t-05-provider-independent-completion.md).
Historical E-T05-001/002/003 and their source hashes remain intact.

Only actual partner/staff/notification activation remains deferred: accepted
Payluk custody, bank-name, refund, fee/finality and statement contracts; GIGL
signed delivery evidence; real E-04 staff authority; and E-05 external delivery
acceptance. Production registries remain denied until those gates are met.
Local implementation is not a claim of live bank or carrier acceptance.

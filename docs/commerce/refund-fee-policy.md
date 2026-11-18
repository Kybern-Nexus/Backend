# Voluntary refund fee implementation — 18 November 2026

Policy `voluntary-refund-retained-fees-v2` is disclosed in new purchase return-policy
snapshots. Existing snapshots without it keep legacy entitlement rules. Standard
new-sale commission is 500 basis points; revised deals use the rate actually
locked on the sale (0, historic 300, or 500). Waitlist waiver timing is unchanged.

`refund_plans.scope` derives fee deductions from immutable ledger-item allocations,
refunded quantities, authorized reason and authority-gated commission-collection
receipts. Seller-fault and deadline cancellations remain exempt. The result
includes gross, retained provider fee, retained collected commission and wallet
net. Cumulative quantity shares conserve kobo. Uncollected commission is reversed;
recorded collection is never inferred from receipt, order status or a pending
commission journal. `record_collection` has no public writer and requires a
canonical provider authority; no current adapter is enabled merely by this policy.

The private refunds overview exposes exact deduction components and whether buyer
confirmation is required. `POST /api/v1/commerce/orders/{order_id}/refunds/confirm-fees`
requires owned buyer session, CSRF, acknowledgement and exact source/version.
The order lock serializes confirmation with financial changes. Confirmation is
immutable and idempotent for that version. Changed collection or scope produces a
new version. The wallet preparation and worker both enforce consent.

The staging wallet worker compares original full-escrow gross separately from net
refund entitlement and verifies canonical actual credit plus original fee. It
never enlarges a transfer, treats retained charges as wallet money, or marks an
unmatched refund complete. A collected-commission refund remains under review
until Payluk's already-released escrow contract is accepted; partial scopes remain
provider-gated. The legacy bank-refund adapter cannot bypass fee-bearing wallet
consent. Existing pending operations whose immutable source plan differs are
reviewed rather than silently altered.

The approved UI's checkout/order policy card shows store return choice and fee
rules before payment. The refund card separately lists gross, Payluk retained
fee, collected commission and wallet net, with an explicit confirmation control.
`/refund-policy` publishes plain-language purchase/refund disclosures. Merchant
benefits show the 5% rate. No refund-fee acknowledgement changes KYC/payout gates.

Original-fee policy is now resolved for disclosed voluntary refunds. A protected
seller-fault refund still owes its full entitlement if Payluk retains an original
fee; its verified supplement/funding route remains outstanding. This change does
not quietly make buyers fund seller-fault shortfalls. Provider commission,
release/partial refunds and full lifecycle remain fixed checklist items 3–5.

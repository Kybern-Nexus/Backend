# Seller refund obligations and payout checks

18 November 2026 — fixed Payluk checklist item 3 remains in progress.

The private merchant proceeds API now reports separately:

- `cash_refund_owed_minor`: approved wallet-refund money still uncredited, after
  subtracting a buyer's explicitly accepted credit grant exactly once.
- `store_credit_owed_minor`: immutable credit grants minus paid redemptions.
  This includes both accepted fee shortfalls and credit restored after a refund.
- `store_credit_reserved_minor`: the part reserved for unpaid purchases. It is
  included in credit owed, not an additional liability.

These amounts are decimal strings of kobo, consistent with merchant proceeds.
They do not create wallet cash, collect commission, debit the seller, alter the
proceeds journals or prove bank settlement. The existing approved merchant
payout screen displays them using its financial notice/card pattern.

For a protected ₦10,000 refund credited as ₦9,800 cash, the original seller owes
₦200 cash until the buyer explicitly accepts same-store credit. After acceptance,
that becomes ₦0 pending cash plus ₦200 credit owed, not ₦400 in obligations.
Reservation leaves ₦200 owed. Cancellation releases the reservation without
forgiving debt. A confirmed purchase consuming the credit discharges it. A
subsequent approved refund restoring the credit creates an obligation again.

The existing unresolved-store payout gate now includes unresolved cash liabilities and inconsistent records, both
when a payout is requested and immediately before its durable submission claim.
Pending cash refunds or inconsistent obligations prevent a new submission. Accepted same-store credit remains visible as debt, but does not by itself freeze all proceeds or create a new cash reserve policy. Existing uncertain
or submitted payouts still use lookup/recovery; this change cannot reverse an
already submitted bank transfer. It does not automatically offset or transfer
funds to settle the debt. An owner change cannot discard the original seller's
obligation. Cash-refund holds follow the original seller binding; a new store owner does not silently clear them.

The liability projection uses one database statement for a consistent view of
refunds, grants and redemptions, with a store/state index on credit uses. It does
not acquire buyer-credit locks, expire reservations or write during a merchant
read. Migration head is `c03n20261118n`. This gate is necessary local protection;
it is not proof of provider-controlled custody, live bank/KYC eligibility or
complete cross-system financial atomicity.

Actual Payluk release, exact commission routing/collection and seller bank
execution remain unavailable until the supported contracts are established.
Current public documentation could not be refreshed in this session; no new
provider capability has been inferred. See the [provider questions and worked
commission case](payluk-seller-settlement-contract.md).

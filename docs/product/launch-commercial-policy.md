# Launch commercial and refund policy — amended 26 November 2026

7 December waitlist amendment: all trusted early waitlist entries, including original
buyers who later become merchants, can qualify after verifying the same email.
The one-time original activation clock and separate provider/delivery charges remain.
See [private import and rebate status](../commerce/waitlist-import-and-waiver.md).

6 December delivery amendment: [courier-delivered buyer review](../commerce/carrier-delivery-receipt-policy.md) enables explicit receipt/dispute without claiming rider-code verification. Delivery alone never starts Payluk’s 24-hour notification period or releases payment.

## Latest owner amendment — 26 November

The [Payluk meeting record](../commerce/payluk-meeting-confirmations-2026-11-26.md)
supersedes earlier statements below where they conflict. This is the approved
new policy; the revised runtime paths are implementation work until tested.

- Payluk holds customer funds. Buyer receipt confirmation releases undisputed
  proceeds. Otherwise use the seller-requested Payluk notification/24-hour
  response process for a delivered order, replacing the earlier three-day rule.
  Delivery alone does not start an automatic local 24-hour release timer.
- Payluk processing fees are charged at payment and are non-refundable.
  Withdrawal fees/VAT arise on payout; failed payouts reverse their fees too.
  Continue using actual quotes and canonical outcomes, not assumed zero charges.
- MartsPlaza commission is collected after delivery and, once actually collected,
  is retained on both voluntary and seller-fault refunds. For seller fault, the
  seller funds retained company commission and processing charges so the buyer
  receives the full approved entitlement. No buyer deduction is permitted for
  those seller-fault costs. Waived/uncollected commission is not a retained fee.
- Refund allocated original delivery on pre-dispatch cancellation. This is the
  owner's product rule; third-party carrier costs must not silently reduce the
  approved buyer amount.
- Any amount can move between Payluk wallets. The ₦1,000 bank payout minimum
  remains separate from wallet transfers and escrow creation. Implement small
  seller-funded cash shortfalls; keep existing accepted store credit conserved.
- Eligible waitlist waiver and after-release refund funding/recovery are
  MartsPlaza responsibilities, not unresolved requests for native Payluk features.

The 5% pre-promotion commission basis, excluded delivery, qualifying 30-day waiver
and exact item allocations remain. Version new disclosures/financial terms;
existing immutable paid terms and accepted refunds are not rewritten. A policy
answer does not itself change runtime flags, balances or executed payments.

## Earlier policy detail and unchanged rules

This owner-approved amendment supersedes the previous 3% launch rate and the
seller-borne original processing fee for voluntary refunds. Existing immutable
paid-sale terms and accepted refunds are not rewritten retroactively.

## Sales commission

MartsPlaza charges **5%** per successfully completed item's agreed merchandise
price before merchant promotional discounts, excluding delivery. Negotiation
changes the agreed price; a later merchant promotion does not reduce this base.
Use exact integer kobo and half-up rounding per item. Eligible verified waitlist
merchants retain the one-time 30-day waiver from first qualifying store
activation; reopening cannot restart it. A sale's actual rate and waiver lock
when payment is confirmed. Existing locked 3% sales retain their rate.

Example: listed ₦10,000, negotiated ₦9,000, promotional discount ₦1,000:
buyer merchandise payment ₦8,000; standard commission ₦450; waived commission
₦0. Reject promotions unable to cover commission and confirmed provider charges.
Unknown provider costs never become zero.

Successful-sale charges remain deducted from merchant proceeds. With ₦10,000
merchandise, no promotion/waiver/delivery/tax and an illustrative provider-only
2% charge: commission ₦500, provider charge ₦200, seller net ₦9,300; during the
commission waiver, seller net ₦9,800. Actual provider quotes override estimates.
A global Payluk commission percentage alone cannot implement per-store waivers
and pre-promotion commission bases.

## Merchant return choices and protected remedies

Change-of-mind returns are off unless the merchant enables them. When enabled,
default to seven days from verified receipt, unused/unopened goods, buyer-paid
return shipping; exclude opened food and perishable food. Disclose the store's
choice and conditions before payment and freeze them with the purchase. Later
policy edits do not change existing purchases.

A no-change-of-mind-returns setting does **not** remove remedies for wrong,
faulty, damaged, misdescribed or undelivered goods. The owner explicitly confirmed
on 18 November that fee deductions below apply only to voluntary returns and
buyer-requested cancellations. Seller-fault refunds remain protected in full.
Seller-fault return shipping remains seller-paid. Missed-dispatch/deadline
cancellations are not treated as voluntary buyer cancellations.

## Retained fees for voluntary refunds

For a newly disclosed voluntary cancellation or an eligible agreed change-of-mind
return, calculate the approved scope's gross amount, then separately disclose:

- The actual non-refundable original Payluk processing fee attributable to that
  quantity (currently 2% on the provider's applicable basis). Use the original
  sealed fee allocation, not a new blanket percentage or a combined fee mistaken
  for provider-only charges.
- Only the corresponding MartsPlaza commission **already collected**, backed by
  canonical provider evidence. A pending commission journal, delivery/receipt
  confirmation or dashboard estimate is not collection. Waived or uncollected
  commission is reversed/released, never deducted from the buyer.
- The resulting net amount to credit to the buyer wallet.

A ₦10,000 item with ₦200 retained processing fee returns ₦9,800 before commission
collection. If ₦500 commission has already been collected, it returns ₦9,300.
The earlier 3% example of ₦9,500 is superseded for new 5% sales. A historic 3%
sale uses its own locked amount. Discounts and waived commission mean there is
no universal 7% deduction from the buyer's paid total.

Proportionate partial refunds use purchased quantities and cumulative half-up
shares, subtracting prior shares so repeated refunds cannot deduct the same fee
twice. Original delivery is retained for change-of-mind returns; pre-dispatch
cancellations return the canceled items' allocated prepaid delivery share.
Provider-only charges, commission, tax and delivery remain distinct components.
If retained fees leave no positive refund, stop for review rather than create a
negative amount or silent subsidy.

Before a fee-bearing refund is submitted, the buyer sees gross amount, each
retained charge and wallet net, and explicitly confirms the exact version.
Changed scope, fee or collection evidence invalidates that confirmation. Declining
a voluntary breakdown does not waive protected remedies or access to disputes.
No surprise extra refund-processing charge is authorized. This policy removes
the original-fee supplement requirement for covered voluntary refunds; the
seller-fault funding shortfall remains an actual provider/funding requirement.

## Wallet and bank withdrawals

Approved refunds credit the buyer's provider-held wallet; MartsPlaza does not
hold customer funds. Only verified actual credits become available. Pending
money is shown separately. Bank withdrawals are independent buyer requests with
verified bank details and a fresh dynamically quoted fee including applicable
VAT. Minimum amount reaching the bank is ₦1,000, plus sufficient wallet balance
for the fee. Show bank net, fee, total debit and remaining balance before explicit
confirmation. Smaller balances remain in the wallet; do not confiscate them or
silently mark them bank-paid. Changed bank details or expired/changed fee quotes
require fresh consent. The separate bank withdrawal fee remains buyer-paid,
including on protected refunds, as previously approved.

## Implementation and partner gates

The application implements new-sale 5% arithmetic, historical locked-rate
compatibility, purchase disclosures, exact refund deductions and buyer consent.
Commission collection evidence is internal and authority-gated; no browser can
claim funds were collected. Held full-escrow staging refunds may execute only
when the provider's exact credit/fee matches the consented obligation. Partial
and already-released escrow refunds still require accepted provider capabilities;
showing a quote never implies an unsupported transfer has been enabled.

Billing, custody/release, commission routing, provider fee/tax contracts and full
live lifecycle acceptance still gate production enablement. The owner-approved
[merchant verification launch policy](merchant-verification-launch-policy.md)
uses resolved/confirmed bank eligibility for Payluk, with no blanket identity
or CAC document requirement.
[Refund implementation](../commerce/refund-fee-policy.md) records operational
limits. [Refund privacy records](../privacy/refund-records.md) must be included in
the complete production privacy notice and retention schedule before launch.

## Unchanged launch allocation and market scope

Allocate merchant-funded store discounts proportionally across explicitly
eligible items' agreed pre-promotion prices; allocate original delivery by
merchandise weights. Use deterministic largest remainders and immutable line
keys to conserve every kobo. Example: ₦10,000 clothes and ₦5,000 shoes share a
₦1,500 discount as ₦1,000 and ₦500. A seller-fault refund of the shoes also returns
their ₦500 share of a ₦1,500 original delivery fee. Approved 2 kg of a 10 kg
₦20,000 purchase has ₦4,000 gross merchandise refund before the applicable
voluntary retained-fee rule; protected refunds retain the full gross entitlement.

Match waitlist eligibility to the merchant's verified email and first store
opening for orders with a published product. Closing/reopening does not restart
the one-time waiver; payment-time locking preserves it through later fulfilment.
Store activation history requiring review is never assumed eligible or ineligible.

Owner scope clarification, 19 November 2026: MartsPlaza targets Nigeria
nationwide, including platform delivery eligibility and marketing. Akure is an
initial operating/test location, not a delivery restriction. Actual courier
serviceability still requires validated addresses and provider quotes; empty or
wildcard locality lists do not guarantee a courier for every route. Display advertising, labelled
sponsored stores/products and promotions remain potential revenue streams, not
assumed launch revenue or permission to influence Marts's negotiation decisions.

## Owner amendment — same-store refund debt credit (18 November 2026)

A buyer may choose to use a seller-owed protected-refund shortfall against a later
purchase from the same store. The obligation remains owed until supported cash
funding or actual credit redemption satisfies it; offering credit does not make
an incomplete refund complete. This is distinct from Payluk-held wallet cash and
merchant promotions. Record source, buyer and seller; prevent double spending or
duplicate cash/credit recovery. Failed payments and refunded later purchases need
correct reservation release/credit restoration.

The owner's example of ₦1,000 goods minus ₦200 credit leaves ₦800, below the
current Payluk standard-escrow minimum of ₦1,000. Do not pretend that checkout is
enabled or silently change the amount. The implemented mixed-payment flow and remaining
provider constraints are recorded in [same-store credit](../commerce/refund-store-credit.md).
No forced future purchase, forfeiture or expiry has been approved.

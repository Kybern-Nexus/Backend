# Launch commercial policy — 2026-10-26

## Confirmed by the product owner

Additional return defaults confirmed on 2026-10-29:

- Change-of-mind returns are disabled unless the merchant enables them. Enabled
  policies default to seven days after verified receipt, unused/unopened goods,
  and buyer-paid return shipping. Merchants can configure their disclosed terms
  for future purchases; existing purchases retain their frozen policy.
- Opened food and perishable food are excluded from change-of-mind returns.
  Faulty, incorrect, damaged and misdescribed goods remain protected.
- Paid pre-dispatch cancellations refund the cancelled quantities' proportional
  prepaid delivery share. The seller bears any non-refundable booking or provider
  charges; those charges must not be silently deducted from the buyer's refund.

- MartsPlaza intends to earn commission per product sale. Zero commission for all
  merchants indefinitely is not the launch business model.
- Eligible merchants who joined the advertised waitlist receive zero MartsPlaza
  commission for **30 days from store activation**.
- MartsPlaza-arranged delivery launches **within Akure**, replacing the previous
  nationwide launch scope. Merchant-configured delivery and nationwide browsing
  are separate concerns.

## Agreed commission policy

Product-owner approval: 2026-10-26. Charge 3% MartsPlaza commission on each
successfully completed item. Product-owner correction: merchant promotional
discounts do not reduce the commission base (₦10,000 before discount carries
₦300 commission even if paid price is ₦9,000). PricePal negotiation does change the base: use the agreed negotiated
price before any promotional discount; absent negotiation use the agreed listed
price before promotion. Negotiation and promotion are distinct. Exclude delivery from the base; tax treatment remains to be agreed. Disclose
actual payment/escrow provider charges separately. Do not bill for listing,
chatting, negotiation, failed payment or an uncompleted sale. Exact provider
charges, caps, tax treatment and remaining partial-refund/cancellation allocation
are not yet fully agreed. This document does not enable billing.

Illustration only, assuming 3% MartsPlaza commission and 2% provider cost, both
borne by the seller, no other charges, and no refunded amount:

| Final item total | MartsPlaza commission | Illustrative provider cost | Merchant net | Merchant net during commission waiver |
| --- | ---: | ---: | ---: | ---: |
| ₦1,000 | ₦30 | ₦20 | ₦950 | ₦980 |
| ₦10,000 | ₦300 | ₦200 | ₦9,500 | ₦9,800 |
| ₦50,000 | ₦1,500 | ₦1,000 | ₦47,500 | ₦49,000 |

The 2% figure is Payluk's published merchant escrow fee, not a negotiated quote
or total cost guarantee; collection/payout/VAT and refund costs may add more.
Source: [Payluk fees](https://www.payluk.ng/help/fees), read 2026-10-26.
The 3% is the agreed launch rate, not a claim that it is an industry standard or a
proven sustainable rate. Validate food/fashion merchant margins and contribution
per order after infrastructure, model usage, support, fraud and dispute costs.
Waiving platform commission does not automatically waive third-party charges;
make the distinction explicit before checkout and in waitlist communications.

## Agreed original-delivery refund rule

Product-owner approval: 2026-10-26. For a seller-fault item refund, also refund
that item's proportional share of the original store delivery charge, based on
its share of the merchandise total. For a merchant-approved change-of-mind
return, the original delivery charge is not refunded.

Example: ₦10,000 clothes + ₦5,000 shoes + ₦1,500 original delivery. If the shoes
are wrong and fully refunded, refund ₦5,000 merchandise plus ₦500 original
delivery, before any other separately agreed adjustments. A change-of-mind return
of those shoes refunds no original delivery charge. Return-shipping, provider-charge and commission-reversal rules
are now agreed separately below.
Exact kobo remainders are implemented. The proportional partial-quantity basis
is now approved below; execution and cumulative refund bounds still need implementation.

## Agreed commission reversal and fee responsibility

Product-owner approval: 2026-10-26.

- Fully or partly refunded merchandise reverses the corresponding MartsPlaza
  commission. Reverse commission proportionally to refunded quantities, including
  discounted items: half the quantity reverses half the original commission, and a
  full refund reverses all of it. Use cumulative exact calculations so repeated
  refunds cannot reverse more than the original commission.
  Reversal execution and recovery after an earlier withdrawal require the
  eventual financial/provider protocol; this policy does not assume Payluk
  automatically reverses its platform commission.
- Sellers bear payment/escrow provider charges on successful sales. For a
  seller-fault refund, the seller bears non-refundable original payment/escrow
  charges. Owner amendment, 2026-11-17: the buyer pays the bank withdrawal fee
  on all refunds, including seller-fault refunds. Fetch the fee dynamically,
  show gross refund, all-in withdrawal fee and exact bank net, and obtain explicit
  buyer confirmation before execution. A changed/expired quote requires fresh
  confirmation; never deduct the original seller-borne escrow fee as a substitute.
- Any change-of-mind refund charges must be disclosed before the buyer agrees.
  Exact charges remain dependent on the selected provider contract, not a
  hardcoded estimate.
- Sellers pay return shipping for wrong, faulty or misdescribed goods; buyers
  pay for merchant-approved change-of-mind returns. A waiver or different
  arrangement must be explicitly agreed and recorded before return shipping.

## Agreed partial refunds and promotion eligibility

Product-owner approval: 2026-10-26.

- Approved partial-quantity refunds use the amount actually paid for that
  quantity. Example: 10 kg paid at ₦20,000, with 2 kg refunded, returns ₦4,000
  merchandise. Seller-fault refunds additionally include that quantity's
  proportional original-delivery share. Refundability/category eligibility is
  determined separately; this does not make all food returns eligible.
- Match the merchant's verified email to the waitlist. Start the one-time
  30-day waiver when the store first opens for orders with a published product.
  Closing/reopening does not restart it. Lock each sale's commission when payment
  is confirmed, so later delivery does not change the agreed commission.
- Persist eligibility, activation and payment-time policy facts server-side;
  device state or a new store must not silently restart a promotion. These
  records and lifecycle transitions still need implementation.

## Confirmed negotiated-price example

Listed ₦10,000, negotiated ₦9,000, promotional discount ₦1,000: merchandise
payment is ₦8,000 and platform commission is ₦270, before provider charges.
An approved half-quantity refund returns ₦4,000 merchandise and reverses ₦135
commission; seller-fault original-delivery refunds are additional. Full quantity
refund returns ₦8,000 merchandise and reverses all ₦270 commission. Eligibility
and provider-charge/return-shipping rules remain separately applicable.

## Agreed merchant promotion allocation and shortfall rule

Product-owner approval: 2026-10-26. Spread a merchant-funded store-wide discount
proportionally across explicitly eligible items' agreed pre-promotion prices.
The ₦10,000/₦5,000 example with ₦1,500 discount allocates ₦1,000/₦500.
Commission still uses each pre-promotion agreed price; paid/refund amounts use
the resulting discounted price. Conserve all kobo using deterministic largest
remainders and frozen immutable line keys.

Reject a promotion if merchandise payment cannot cover the platform commission
and confirmed provider charges. Explain the shortfall before checkout; do not
create an implicit negative seller balance or platform subsidy. Unknown provider
fees cannot be replaced with zero. The internal per-line calculation requires
confirmed charges for every line; provider allocation facts must come from its
validated contract, not guessed tax or gateway formulas.

## Remaining implementation decisions

The negotiated-price/promotion distinction, proportional commission reversal,
store-wide proportional discount allocation and fee-shortfall rejection are
approved. Tax applicability/rates need verified financial/provider facts; no
blanket product tax rate or exemption is inferred. Exact provider charges, refund recovery and late/uncertain payment
semantics need actual provider contracts. No policy is marked fully resolved
until its outstanding parts are recorded and verified.

## Calculation convention implemented in C-01

Proportional original delivery shares use largest fractional remainders with
immutable line-key tie breaking, so no kobo is lost and item order cannot alter
results. The 3% per-item calculator uses rational half-up kobo rounding. These
helpers do not enable billing or infer promotional eligibility. Partial-quantity
policy is now approved; implementation remains outstanding. The calculator takes
a caller-supplied commission base. Future authoritative selection must use the
agreed negotiated/listed amount before promotion, with actual paid amounts kept
separately for refunds. Other-charge allocation remains open.

## Implemented arithmetic follow-up

Internal promotion breakdowns now separate commission base, promotional discount,
paid merchandise, explicit provider charges and seller net. Cumulative refund
entitlements use exact purchased/refunded quantities and separate seller-fault
quantities. Repeated partial refunds derive deltas from cumulative rounded totals,
so the final refund exhausts the original paid amount/commission without extra
kobo. Mixed change-of-mind and seller-fault quantities cannot refund all delivery
automatically. The owning workflow still must authorize, lock, persist and
deduplicate refunds; these calculations alone do not execute them.


## Owner amendment — refunds to buyer wallets (18 November 2026)

Approved refunds credit the buyer's MartsPlaza wallet, with funds held by the
financial partner (currently Payluk), rather than automatically paying a bank
account. This destination is disclosed before purchase and again during the
refund request/resolution. Wallet credit and bank withdrawal are separate events.
No displayed accounting entry can create funds or substitute for verified
provider credit. Buyer wallet access and transaction history are buyer-private.

Bank details are required only when the buyer requests a bank withdrawal. They
may withdraw an eligible amount from confirmed available wallet funds after bank
verification and confirmation of a fresh provider quote. Minimum amount reaching
the bank is ₦1,000. The balance must also cover the quoted fee: at the observed
₦10.75 quote, sending ₦1,000 requires ₦1,010.75 available. Fetch the fee rather
than hardcoding that example. Show bank amount, fee including applicable VAT,
total wallet debit and remaining available balance before explicit confirmation.
Changed/expired quotes or changed bank details require fresh confirmation.

A refund below the withdrawal minimum can still be credited to the wallet and
remain there until the buyer has enough eligible balance to withdraw. Do not
mark it as bank-paid, automatically submit a withdrawal, confiscate it, or impose
an undisclosed alternative. This amendment does not authorize wallet deposits,
peer transfers, automatic spending or MartsPlaza itself holding customer money.

Original seller-borne payment/escrow fees remain the seller's responsibility.
The approved gross refund entitlement does not shrink merely because Payluk
retains its fee. Record only the amount actually credited as available and show
any outstanding refund amount as pending; do not mark the full refund complete
until verified credits satisfy the approved entitlement. The exact seller-fee
shortfall funding route remains a provider blocker, not an approved buyer charge.

# Seller-owed refund credit — owner decision, 18 November 2026

## Agreed remedy

A protected seller-fault refund's original-fee shortfall remains a debt owed by
that seller to that buyer. The buyer may elect to apply it to a later purchase
from the same store. It is not forfeited, a MartsPlaza subsidy, a Payluk wallet
credit, or evidence of a bank transfer. The merchant cannot force another
purchase as a condition of retaining the refund entitlement.

Owner example: seller owes ₦200; goods cost ₦1,000; apply ₦200 and collect ₦800.
This describes the intended product behavior, not an enabled payment contract.
The outstanding amount is kept pending until an actual monetary top-up or a
successfully completed credit application satisfies it. Do not mark the original
refund fully settled merely because a future credit has been offered.

## Minimum-payment limitation

Our current Payluk standard-escrow contract requires at least ₦1,000. The
implementation enforces this in `payluk_escrows.current`; lowering a UI total does
not remove it. Therefore the owner's ₦800 remaining-payment example cannot run
through the present integration. ₦1,200 goods less ₦200 credit would leave ₦1,000,
but mixed credit/payment accounting still must be implemented before enabling it.
Bank withdrawal, wallet-transfer and standard-escrow minima are distinct.

Do not inflate a payment, send an oversized seller transfer, silently consume
only part of the chosen credit, or take credit without supplying goods. If a
chosen credit would leave an unsupported cash amount, explain the constraint
and let the buyer change the basket or decline credit application. Do not turn
the limitation into a hidden expiry or forfeiture. Provider support for a lower
minimum/alternative funding path requires confirmation; this document sends no
message to the provider.

## Required implementation before redemption

- Derive a debt only from the original protected approved entitlement and verified
  actual credits. Link it to buyer, original seller/store, source and currency.
  A browser cannot invent a balance; estimates and unmatched provider records
  cannot create one. Superseding cash credits must reduce the same obligation.
- Show wallet cash and same-store money owed separately, by meaningful store name.
  The buyer explicitly selects credit and reviews merchandise value, credit used,
  cash payable and any fees. It is not a merchant promotional discount: preserve
  the agreed pre-promotion commission basis and the sale's actual waiver.
- Reserve credit atomically during checkout/payment. Concurrent orders cannot
  spend the same debt twice. Retry keys bind scope and amount. An uncertain
  payment retains its reservation until its canonical outcome is known.
- Consume credit only on the supported authoritative paid-order transition.
  Cancelled/expired unpaid attempts release it; failed or uncertain provider
  writes must not erase or duplicate it. Do not treat cash funding of ₦800 as
  proof of a ₦1,000 cash payment.
- Split later refunds between their actual cash-paid basis and restoration of
  used store credit. Restore the proper original obligation once; do not credit
  the same amount both to Payluk cash and to store credit. Keep proportional
  quantity allocation, fee consent, dispute holds and commission handling exact.
- Preserve liability through suspension/closure or ownership changes. Do not
  silently move it to another seller, impose expiry, or force conversion instead
  of an eventual supported monetary refund. Any additional restrictions need an
  explicit product decision rather than an implementation guess.

## Current status

**Policy recorded; redemption not implemented or enabled.** Current wallet
refund records retain actual credited money and the outstanding protected
shortfall. Checkout, payment matching and sale/refund accounting currently use
cash-only assumptions; changing just the displayed total would break them.
Implement the mixed-credit funding/reservation/refund contract with concurrency
and uncertain-result tests before presenting an apply-credit control.

This work belongs inside existing fixed checklist item 2, with the minimum and
provider financial-contract acceptance in item 4 and actual lifecycle acceptance
in item 5. It does not create a new numbered Payluk checklist item or mark item 2
complete. Item 3 seller-release/commission/withdrawal work remains in progress.

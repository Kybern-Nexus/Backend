# Seller-funded outstanding cash refunds

Updated 26 November 2026. This is part of fixed Payluk checklist **item 2**.
It implements the owner's any-amount wallet-transfer confirmation for a protected
original escrow refund whose retained processing fee left a buyer cash shortfall.
It does not close post-release refund funding or retained collected commission.

## Merchant and buyer experience

In `/seller/proceeds` or `/seller/payouts`, **Outstanding cash refunds** lists the original order's
public reference and amount still owed. The merchant selects **Review refund
payment**. A worker reads the original buyer's bound Payluk customer, resolves
that recipient with Payluk and creates a wallet-transfer intent. The merchant
reviews the exact amount the buyer receives, actual provider transfer fee and
total debit, then explicitly confirms the unexpired quote. The fee is never
assumed to be zero. The current browser sign-in must be recent.

Only eligible available proceeds from this original seller's paid Payluk orders
in the same store can fund the debit. If those proceeds cannot cover amount plus
fee, confirmation is rejected before execution. This workflow is not a general
wallet transfer or an external balance top-up. The buyer's full protected refund
entitlement stays owed when funds are unavailable.

For example, an approved ₦10,000 seller-fault refund first credits ₦9,800 while
Payluk retains the original ₦200 processing fee. The original seller can pay that
remaining ₦200 as actual cash. Both customer-scoped canonical transactions—the
seller debit and original buyer credit—must match before the extra ₦200 becomes
available in the buyer wallet. The original ₦9,800 receipt is preserved, not
rewritten to ₦10,000. Any separately quoted transfer fee is charged to the seller.
The buyer still independently requests a bank payout of at least ₦1,000 and
consents to its separate fee. Small wallet transfers do not lower that bank limit.

An already accepted same-store credit cannot also be paid as cash. Creating a
current cash quote temporarily excludes a competing store-credit grant; expired,
unconfirmed quotes do not trap the buyer. Confirmation and store-credit acceptance
serialize, and database checks reject conflicting grants. Confirmed uncertain
transfers preserve reservations until evidence establishes their result.

## Execution and recovery

- Scope is server-derived from the approved refund, immutable original order
  binding and seller identity. Browser requests cannot provide another recipient,
  payment customer, bank, transfer amount or provider fee.
- Cookie authentication, CSRF, ownership, bounded requests and recent sign-in
  protect mutation routes. Responses are private/no-store. Provider customer
  details and canonical observations are encrypted, not returned in public DTOs.
- Outbox/deadline/worker phases use the shared provider account budget. A committed
  fence precedes each financial write. Lost create/execute acknowledgements use
  canonical history; they never blindly create or execute another transfer.
- Confirmation reserves amount plus fee from available proceeds. Concurrent
  seller withdrawals share the store gate and order locks. Only a matching zero-fee failure without an earlier successful receipt
  returns the reservation. A charged-fee failure or contradictory prior success
  requires reconciliation rather than assuming a wallet-transfer fee was returned. Mismatched or uncertain evidence keeps it held.
- Cash credit and balanced source/refund journals, shortfall compensation and
  quantity settlement commit together. Sender success alone is not buyer cash.
- Successful transfers receive read-only checks for the configured settlement-monitoring
  window (30 days by default), alternating original seller and buyer histories at
  `PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS` (15 minutes by default). A changed result creates an
  immutable reconciliation flag, holds the affected buyer cash and blocks seller
  payouts. It neither resends a refund nor erases the successful receipt. A hold
  exceeding the remaining wallet balance requires reconciliation before another
  withdrawal. Missing network responses retry through durable recovery.

## Deployment and testing

Apply migrations through `c02b20261126b` using the usual migration service before
starting the updated API, worker and dispatcher. `c02a20261126a` precedes it and
adds failed/reversed bank withdrawal receipt protections. Funding history prevents
a destructive downgrade. No new provider key or test-only adapter is introduced:
the existing common Payluk keys, endpoint, merchant identity, encryption/binding
keys and buyer-wallet activation settings apply in each configured environment.

Test with an original protected partial refund and another verified released
Payluk order belonging to that seller. In merchant proceeds, review the quote,
confirm once, observe processing, then verify the buyer wallet receives exactly
the outstanding amount. Insufficient proceeds must show a persistent error and
leave the debt owed. Try accepting the buyer's eligible store-credit offer while
a cash quote exists; both remedies must not succeed. Existing accepted grants are
preserved. Do not manufacture financial receipts or edit database balances to
claim provider acceptance.

Local PostgreSQL, HTTP and browser evidence is recorded in
[the funding evidence](../implementation/evidence/payluk-refund-funding-2026-11-26.md).
The browser component checks use explicit HTTP fixtures; the backend workflow
checks use real isolated PostgreSQL with synthetic provider I/O. Neither proves
that Payluk sent the newly expected sender/receiver receipt shape. Execute and
record that provider-backed lifecycle under checklist item 5 before calling the
new cash path provider-verified. Unknown receipt shapes remain held for review.

## Still outside this completed slice

Post-release refunds and seller funding of retained collected MartsPlaza commission
remain item 2 implementation. Local commission waiver/cash routing, the adopted
24-hour seller-request process and item isolation remain item 3. Additional seller
funding sources, operational resolution of held transfers and actual provider
lifecycle acceptance must not be inferred from this original-fee supplement flow.

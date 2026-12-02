# Seller-funded outstanding cash refunds

Updated 28 November 2026. This is part of fixed Payluk checklist **item 2**.
It implements original retained-fee cash supplements and approved refunds after
verified buyer-confirmed release of an original standard escrow. It supports
whole and partial approved quantities within that original single-line sale.
The limits below remain part of fixed item 2; this is not blanket completion.

## Merchant and buyer experience

In `/seller/proceeds` or `/seller/payouts`, **Outstanding cash refunds** lists the original order's
public reference and amount still owed. The merchant selects **Review refund
payment**. A worker reads the original buyer's bound Payluk customer, resolves
that recipient with Payluk and creates a wallet-transfer intent. The merchant
reviews the exact amount the buyer receives, actual provider transfer fee and
total debit, then explicitly confirms the unexpired quote. The fee is never
assumed to be zero. The current browser sign-in must be recent.

For an original-fee supplement, eligible available proceeds from the original
seller's paid Payluk orders in the same store fund the debit. After verified
release, the approved case's original held/disputed funds are used first, together
with its reversible, uncollected commission. Remaining needs use eligible
available seller proceeds, including available funds from that original sale.
Collected company commission cannot be reused as seller cash. If those proceeds cannot cover amount plus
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

Apply migrations through `c02c20261126c` using the usual migration service before
starting the updated API, worker and dispatcher. `c02a20261126a` precedes it and
adds failed/reversed bank withdrawal receipt protections. `c02c20261126c` adds
the released-credit verification phase, explicit funding kind and frozen original
release-evidence fingerprint. Existing original-fee quote hashes remain valid. Funding history prevents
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

## After-release money and policy

A closed escrow status does not authorize a refund transfer. Two budgeted reads
must verify the original completed escrow and its exact original-seller wallet
credit. Currency, token, parties, amount, actual original fee, collected commission,
identity and timestamps must reconcile with the sealed sale. Those encrypted
observations and their fingerprint are frozen into the merchant funding command.
A changed or missing original receipt stops confirmation/execution for review.
No dispute/refund write is sent to an escrow already closed by buyer confirmation.

For a ₦10,000 item with ₦200 original provider fee and ₦500 already collected
MartsPlaza commission, a seller-fault refund still credits ₦10,000. The original
₦9,300 seller proceeds are used first and the seller supplies the remaining ₦700
from eligible funds. The ₦500 company receipt is retained. A voluntary return
instead refunds the buyer's explicitly accepted ₦9,300, retaining the disclosed
₦200 and ₦500 charges. If the company never collected its ₦500, that uncollected
commission can be reversed; a voluntary return refunds ₦9,800. Provider bank payout
charges remain separate and require their own buyer confirmation.

Multiple source accounts on one item must retain their full aggregate reservation;
checking each source share against the same balance would be insufficient. A
verified zero-fee failure restores each original source, including any reversible
commission, rather than converting all returned money into seller available cash.
Transfer progress does not acquire a buyer lock after commerce locks; later cash
holds acquire the buyer lock first to serialize with withdrawals without inversion.

## Financing after the original proceeds were withdrawn

An approved **refund without return** can be financed from the same merchant's
other eligible proceeds when its only blocker is the verified original-proceeds
shortfall. Generic refund eligibility stays false. A separate server-derived
financing flag allows original-release verification, fee review and merchant
funding; it cannot authorize a refund against an open escrow. The original
completed escrow and exact seller credit must still reconcile before a quote.

For example, if the merchant withdrew the original ₦9,300, a protected ₦10,000
refund needs ₦10,000 from other eligible proceeds, plus any quoted transfer fee.
A voluntary refund instead uses the buyer's explicitly acknowledged net amount.
The buyer can review those deductions while financing is pending. Review,
confirmation or a sender acknowledgement does not make money available: only
verified buyer cash and balanced settlement evidence cover the shortfall. A later
transfer reversal reinstates case financial review and the buyer cash hold.

Fresh support requests, missing physical returns, unresolved payout reconciliation,
commission changes, payment recovery and financial holds block this path. A quote
whose conditions change cannot be confirmed; the merchant gets a conflict response
and must review the case. This is not external top-up or unsecured credit.

## Still outside this implemented scope

- Shortfalls requiring physical-return completion and financial-review resolution,
  unresolved hard holds and cases outside the exact approved no-return protocol
  remain item 2 work. Funds are not created when eligible proceeds are insufficient.
- A new case does not borrow another pending refund's encumbered original funds.
  Conflicting/multiple outstanding sources may require review or additional
  eligible seller money. Historical promises to refund already collected company
  commission need their own company-funded reconciliation; old terms are preserved.
- Seller-claimed/24-hour release mapping and ongoing held-escrow item isolation
  remain item 3. This post-release path verifies `COMPLETED`/`CLOSED` buyer-confirmed
  release; it does not guess the unsettled claim mapping or close a partial escrow.
- Actual provider acceptance of the new seller and buyer transfer receipt shapes,
  fee/failure outcomes and completed lifecycle remains item 5. Local isolated
  PostgreSQL/HTTP/browser checks do not establish provider settlement.

See [current release/refund evidence](../implementation/evidence/payluk-released-refunds-2026-11-27.md)
and the fixed checklist for scoped verification and what remains.

See [withdrawn-proceeds financing evidence](../implementation/evidence/payluk-withdrawn-proceeds-financing-2026-11-28.md) for the latest scoped local checks.

## Launch priority amendment — 28 November 2026

The owner deferred advanced physical-return shortfall financing, conflicting
original-source resolution and legacy company-funded reversals until after
launch. Those limits above remain valid, but no longer extend the launch refund
implementation queue. Unsupported cases preserve pending entitlements and support
review. See [current launch scope](payluk-launch-closeout.md).

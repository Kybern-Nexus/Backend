# Payluk buyer refunds and withdrawals

Updated 26 November 2026. Fixed checklist item 2. The same runtime handles
test/live keys and configured endpoints. Capability/policy acceptance is recorded
in [the meeting decisions](payluk-meeting-confirmations-2026-11-26.md); actual
provider execution and bank receipt remain separately evidenced.

Approved refunds credit the buyer's provider-held wallet. Bank details are not
needed to receive that credit. `/account/wallet` shows verified available funds,
outstanding refund amounts, bank verification, exact withdrawal quotes and
withdrawal history. Checkout and order refund screens explain the destination.
MartsPlaza neither receives custody nor invents a wallet balance from a refund
approval, a redirect or an aggregate provider balance.

## Implemented flow

1. Existing approved cancellation/return/dispute sources freeze the exact order,
   original payment binding, beneficiary, source/version and refund amount.
   A confirmed Payluk order takes the wallet path without requesting bank details.
2. For a full original escrow still held by Payluk, committed worker phases
   inspect the escrow, submit the buyer dispute and seller response where needed,
   resolve REFUNDED, paginate buyer history and read the exact credit reference.
   Every provider request uses the shared account budget. An uncertain write is
   inspected rather than automatically repeated. Unsupported states stay held
   for review; the worker does not use SPLIT to release other items early.
3. Only the successful, original-token-correlated credit becomes available.
   Its amount and retained original fee must reconcile to the original refund.
   Provider identity, currency and exact kobo are validated. Credit provenance is
   encrypted, unique and retained; source amounts and financial fences are
   protected by PostgreSQL triggers.
4. A balanced order journal reverses the actual credited cash, including available
   commission, without claiming bank receipt. Full cash refunds settle their quantities; eligible partial cash plus an explicitly accepted same-store debt grant can settle the protected scope without pretending the remainder arrived as cash. Unaccepted partial credits remain incomplete. A missing accounting source
   remains held for reconciliation. Refund orders cannot dispatch or fund seller
   payouts while this separate workflow is outstanding.
5. The buyer independently resolves and confirms their bank account. Only masked
   account details are returned. Bank names come from the provider's current
   server-cached catalog; plaintext bank details are never stored.
6. A withdrawal specifies the amount the bank should receive, at least ₦1,000.
   A durable intent quote reserves available funds while its fee is unknown,
   then reserves exactly bank amount plus provider fee. The screen shows bank
   net, fee including applicable VAT, total debit and remaining available funds.
   The buyer must explicitly confirm the exact, unexpired quote. Recent browser
   authentication, ownership and CSRF checks protect sensitive actions.
7. A committed execution fence permits one payout submission. Timeouts use
   canonical history, never another blind payout. Fee/beneficiary/identity changes
   require review. Unsubmitted quotes expire; unknown outcomes keep funds reserved.
   Successful payouts remain monitored for 30 days. Fully matched canonical failures
   restore the bank amount plus its quoted withdrawal fee. A later matching reversal
   preserves the original paid receipt and restores that same gross amount once.
   Missing/stale/future evidence or changed bank, fee, account or operation stays
   under review with the reservation held. Encrypted observations retain the quote,
   original success and return evidence. Neither a webhook nor a POST acknowledgement
   can release a wallet reservation. This does not refund the original purchase fee.

Withdrawal requests serialize on the buyer row, so parallel requests cannot
spend the same credit. Provider calls run after database transactions commit.
Recovery uses the existing worker, outbox, deadlines and reconciliation sweep.

## Explicit exceptions and fixed checklist ownership

- **Item 2:** [original-fee seller cash supplements](payluk-refund-funding.md) now
  have a merchant fee-review/consent flow, reserved proceeds, original buyer
  cash verification and late-reversal holds. Approved buyer-confirmed post-release refunds now have the same cash flow, including
  retained collected commission at seller cost. Approved no-return cases whose only blocker is withdrawn original proceeds can
  now use other eligible merchant proceeds. Physical-return shortfalls and unresolved
  hard financial holds remain application work; see the guide
  for original-scope and legacy-term limits. Already
  accepted same-store credit and historical paid terms must not be double-paid or
  rewritten. Original payment fees remain distinct from returned bank payout fees.
- **Item 4:** the owner's meeting confirmations establish custody, item isolation,
  any-amount wallet transfers, bank minimum and failed-payout fee return. These are
  not unanswered provider questions. Mapping capabilities into application workers
  remains items 2/3; rate-plan details remain an operational follow-up.
- **Item 5:** changed failed/reversed cash paths have local PostgreSQL acceptance
  with synthetic provider I/O. Actual provider-backed failure/reversal exercises
  remain to be recorded. Earlier valid unchanged lifecycle evidence is preserved;
  no real bank receipt is inferred from a local test or provider acknowledgement.

Historical `review` rows are not automatically rewritten or released by this
migration. Their holds and evidence remain available for controlled reconciliation.

## Development

Run `alembic upgrade head`, including `c02a20261126a` for verified reversal states
and immutable history. The compatibility-named environment setting is
`PAYLUK_STAGING_BUYER_WALLET_ENABLED=false`; Compose maps
`MP_PAYLUK_STAGING_BUYER_WALLET_ENABLED=false` to API/worker/dispatcher.
Matching environment credentials, merchant scope, encryption/profile keys and capture/
reconciliation prerequisites still apply. No credentials are committed.

Automated checks are `verification/test_buyer_wallet_contracts.py` and
`verification/test_buyer_wallet_workflow.py`, with existing refund/fee/deadline
regressions. Run using the project's isolated PostgreSQL/Redis verification
environment; tests prohibit actual provider sockets. Frontend validation includes
TypeScript, focused lint and production build. Live provider/browser acceptance
belongs to item 5 and must remain separately recorded.

## Optional same-store debt credit

The owner approved applying an outstanding protected-refund shortfall to a later
purchase from the same store. This is owed seller credit, not verified wallet
cash. Redemption is implemented with separate goods/cash accounting, atomic reservations, payment outcome fencing and refund restoration, subject to the current escrow minimum. See [the recorded decision](refund-store-credit.md).

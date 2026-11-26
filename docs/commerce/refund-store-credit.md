# Seller-owed refund credit — implemented 18 November 2026

26 November amendment: the owner confirmed that Payluk wallet-to-wallet transfers
support any amount. The former ₦1,000 transfer-minimum assumption below is no
longer a provider constraint. Small cash supplements and post-release funding
are MartsPlaza implementation work; bank payout/escrow minima remain separate.
The existing runtime minimum and cash-transfer path still need alignment. Honor
already accepted credit and prevent duplicate cash/credit recovery; do not force
a new purchase merely because the amount is below the bank withdrawal minimum.
See [the confirmation record](payluk-meeting-confirmations-2026-11-26.md).

## What the buyer receives

A protected seller-fault refund's original-fee shortfall remains a debt owed by
that seller to that buyer. For an eligible sub-minimum top-up the buyer may leave
it pending, or explicitly accept the exact amount as same-store credit. Credit
is not Payluk wallet cash, a MartsPlaza subsidy, or a bank-transfer receipt. There
is no automatic expiry or forced next purchase. Closure or ownership changes do
not erase the original seller's liability; redemption may require review.

The private refund screen separates confirmed wallet cash, outstanding cash and
accepted seller credit. The wallet's spendable/withdrawable cash never increases
when store credit is issued. The original cash journal remains unchanged. A
settlement can reference verified cash plus an accepted debt grant, with
`cash_payment_confirmed=false`; it never certifies that the entire amount arrived
as cash. PostgreSQL verifies that those two sources exactly cover the approved
entitlement before accepting that settlement.

## Eligibility and consent

`POST /api/v1/commerce/store-credit/refunds/{reference}/accept` requires the owned
buyer session, CSRF, literal policy `same-seller-refund-debt-v1`, explicit
acknowledgement and the exact expected amount. A unique original-refund key makes
retries idempotent. Neither a seller nor a browser-supplied balance can issue
credit. Eligibility requires the original approved protected dispute or
seller-deadline cancellation, a verified actual wallet credit with its sealed
cash journal, the original seller/customer binding and a live matching store.
The outstanding amount must fit the original provider-fee allocation and be below
the configured wallet-transfer minimum. Changed scope/amount or mismatched
identity stops issuance. Unaccepted debt remains visibly pending.

The accepted grant records original buyer, seller, store and source. A buyer
cannot redeem another buyer's credit or move it between stores/sellers. Existing
legacy facts remain readable; acceptance rechecks the current authorized scope
rather than rewriting an old refund plan.

## Checkout and payment lifecycle

`GET /api/v1/commerce/store-credit/stores/{store_id}` privately reports available
credit, total owed credit, reserved/unavailable amount, meaningful store name and
current cash minimum. It commits only safe expired-reservation cleanup. Inactive
or changed-owner stores retain the debt but cannot spend the former seller's
credit automatically.

The cart allows an explicit kobo-exact amount; `PrepareCheckout.store_credit_minor`
defaults to zero and zero is omitted from the stored replay payload for historical
compatibility. Reviews do not reserve credit. They freeze goods value, chosen
credit, cash item amounts and fulfilment separately. Credit is allocated
proportionally across goods with deterministic kobo remainders. It is not a
merchant promotion: agreed pre-promotion commission bases and payment-time waiver
rules remain unchanged. Payment still needs enough cash for confirmed fees and
commission; credit never silently subsidizes a shortfall.

Submitting an order atomically reserves its credit. A buyer-scoped transaction
lock, original-source allocations, database conservation checks and unique order
uses prevent double spending. The actual provider amount is only the remaining
cash merchandise plus supported fulfilment/tax; cash evidence does not claim the
goods' full pre-credit value was paid in money. Sale journals and seller proceeds
conserve that actual cash amount.

Confirmed payment consumes the reservation once. Cancellation, confirmed failure
or expired unpaid orders without live payment uncertainty release it. A retry
must reacquire the original amount before creating another payment attempt.
Pending/unknown/review/recovery payments retain their credit reservation. If an
old failed payment later captures after its credit was released/reused, preserve
canonical funding in recovery without allocating stock or consuming credit twice.

## Minimum-payment constraint

Current defaults are separate, configurable kobo amounts:

- `PAYLUK_STANDARD_MINIMUM_MINOR=100000` (Compose: `MP_PAYLUK_STANDARD_MINIMUM_MINOR`).
- `PAYLUK_TRANSFER_MINIMUM_MINOR=100000` (Compose: `MP_PAYLUK_TRANSFER_MINIMUM_MINOR`).

Change them only against confirmed provider terms. The standard minimum is also
enforced by escrow creation, not just UI validation. A ₦1,000 basket less ₦200
credit leaves unsupported ₦800 cash; review is rejected with an explanation.
₦1,200 less ₦200 leaves supported ₦1,000 cash. The buyer can change the basket or
leave credit unused. Credit applies to merchandise; delivery/tax must not mask
an unsupported remaining merchandise amount. Bank-withdrawal minima are separate.

## Later refunds

Refund plans calculate cash entitlement from actual cash-paid item amounts and
calculate credit restoration separately from original used-credit quantities.
Cumulative rounding and settled quantities conserve each kobo. A verified cash
refund restores the corresponding used credit in the same transaction. The
restoration is a new immutable debt grant tied to the settlement, not a second
cash credit. Duplicate receipts cannot restore it twice. Quantity, original use,
original seller and total restored amount are checked. Authorized credit-only
refund scopes can restore credit without inventing a cash payment or requiring
bank details. Monetary partial/released-escrow operations remain provider-gated.

## Audit, retention and validation

Grants and events are immutable. Consumed uses cannot change; released credit
cannot be consumed without a fresh reservation. Database checks bind allocations
to the buyer/store/order, bound each source and require confirmed payment for
consumption. Credit events reference the credit-use row rather than reacquiring an order FK
lock during expiry cleanup; concurrent expiry and cancellation are regression-tested.
Historical credit orders/audits are excluded from ordinary unpaid
checkout cleanup; populated schema downgrade requires explicit archival.

The focused suite covers actual PostgreSQL conservation, buyer/store boundaries,
consent, production-style payment/refund execution, duplicate receipts, failure,
late capture, concurrency, expiry/uncertainty, audit immutability and retention.
Its opt-in Playwright journey uses real cookie sessions, CSRF, FastAPI routes and
SQL at 390px/1440px: accept credit, select it in the cart, review cash/goods split,
submit/reserve and cancel/release. Synthetic provider adapters are explicitly
separate from real Payluk bank/custody acceptance.

## Completion scope and remaining partner gates

This implements the authorized small-shortfall credit remediation within fixed
checklist item 2. The staged held-escrow refund, wallet and withdrawal workflow is
implemented; this does not enable production payments or certify bank receipt.
The exact live monetary supplement route (including larger shortfalls), partial
and already-released escrow refunds, fee/finality and custody acceptance remain
explicit partner-integration gates under item 4; full provider-backed lifecycle
acceptance remains item 5. Cash supplements do not execute through this credit
module. Their outstanding amounts remain owed until supported verified funding;
they are never silently written off or represented as spendable wallet money.

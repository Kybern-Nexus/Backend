# C-01: implemented checkout checks and deferred completion

## Available now

Persistent account and guest carts group items by store. Sign-in carries verified
guest selections into the account. Listed and accepted negotiation prices are
server-derived. One-store checkout reviews are immutable, private snapshots;
other stores stay in the cart. Merchant physical pickup and seller delivery
settings have explicit coverage, fees and timing, with unknown values retained.

`POST /api/v1/commerce/cart/checkouts/{review_id}/validate` rechecks an owned,
unexpired review using the same server-side selection validator as review
creation. It checks the account, cart revision and selected keys, store/product
availability, exact prices, accepted agreement validity, aggregate shared stock,
and selected fulfilment revision/fee/coverage. Changed snapshot facts also
require a fresh review. A cart revision change is deliberately conservative:
even editing another store requires preparing a new review.

The endpoint returns `current`, `changed` or `expired`, a safe explanation and a
check timestamp. Unknown fulfilment remains outstanding; no method is inferred
from later merchant settings. Old immutable reviews remain readable. The buyer
can run this check from the checkout review page and return to the cart when a
new review is needed. Cookie ownership, CSRF and private/no-store responses apply.

This is a point-in-time check. It does not extend expiry, create another review,
change the original snapshot, reserve stock, remove cart items, place an order,
charge money or authorize a later payment. The eventual order/payment operation
must revalidate again in its own transaction and coordinate with C-02. A previous
successful validation response must never be trusted as payment authority.

## Deferred work and closure conditions

| Work | Dependency / responsible role | Required implementation and evidence |
| --- | --- | --- |
| Item-level allocation of delivery, discounts, fees and tax | DEC-12; product/financial/engineering | Agree which charges apply, distribution and remainder rules, treatment of partial quantities and item refunds. Implement exact integer accounting with invariants proving allocated sums equal charged/refunded totals. No allocation policy is invented in this checkpoint. |
| Final payable checkout and order creation | DEC-12, allocation implementation; commerce engineering | Freeze complete financial/item/fulfilment terms, revalidate live authority and availability, add idempotent order creation and remove only committed store selections. Verify concurrent retries, changed carts/prices, expired deals, ownership and failure atomicity. Current reviews remain nonpayable. |
| Payment and merchant withdrawals/refunds | Financial custody/provider contract (DEC-01), provider capability and KYC; product/financial/payments engineering | Confirm provider-controlled custody, release, dispute holds, refunds and withdrawal semantics. Verify signed webhooks, deduplication, settlement/reconciliation and failure recovery in sandbox before enabling money movement. No platform-held balance or provider capability is assumed. |
| Payment/reservation stock coordination | C-02; inventory/payments engineering | Implement the agreed payment-secures-stock default and explicit merchant alternatives. Prove no overselling under parallel purchases, retries, expiration and failed payment. Cart, negotiation acceptance and review validation never hold stock. |
| MartsPlaza Akure launch delivery option | Provider choice, credentials and serviceability contract; product/logistics/integration engineering | Implement configurable carrier adapter, actual address/product serviceability and live quote expiry; bind accepted quote to checkout. Test unsupported addresses/items, provider outages and changed prices. Merchant-declared coverage is not proof of platform coverage. Product-owner update on 2026-10-26 limits platform launch delivery to Akure; exact zones still require verified serviceability. |
| Recipient-data/expired review lifecycle | Launch retention decision; product/security/engineering | Define retention, deletion/export and audit obligations for review addresses and expired records; implement bounded cleanup and prove it preserves live cart/order/financial records. No destructive TTL is guessed. |

C-01 stays `in_progress`; its final checkout acceptance criterion stays pending.
C-02 and payment/fulfilment modules retain ownership of their respective work.
Provider-independent review validation is complete, not a substitute for these
completion conditions. Existing frontend lint findings remain tracked separately.

## Verification checkpoint

Exact commands, working-tree source hashes and final counts are recorded in
E-C01-006 and `c-01-validation-source-snapshot.json`. No new migration or external
provider call is required. Changes are local until explicitly committed/pushed.

## Manual local verification

1. Sign in as a merchant and open **Profile → Delivery and pickup** (`/fulfilment`).
   Enable physical pickup or seller delivery and save explicit fees/timing.
2. Sign in as a verified buyer, add a listed product to the cart, select that
   store's fulfilment method and prepare its checkout review.
3. Choose **Check prices and availability**. With unchanged live selections,
   the result says the saved review still matches. Payment remains unavailable.
4. In the merchant session, change the selected fulfilment fee or product price.
   Check again in the buyer session: the result requires reviewing the cart
   again, while the original saved amounts remain unchanged.
5. Expired reviews ask for a new review. Viewing or validating another buyer's
   review is denied; internal identifiers are never displayed as user labels.

This uses local PostgreSQL and the existing browser authentication flow; no
payment, delivery provider or live AI request is needed for these checks.

## Results (2026-10-24)

- Focused cart/fulfilment integration: **28 passed**.
- Full isolated backend/broker verification: **475 passed**.
- Real-browser integration: **19 passed**, including the buyer's live validation action.
- Frontend production build (including TypeScript) and changed-file ESLint: passed.
- Lint baseline: unchanged nine existing errors and one warning; full lint still fails.
- Ruff F checks and tracker/whitespace/source-integrity checks: passed.
- No schema change; prior migration evidence remains E-C01-005.

## Financial calculation follow-up (2026-10-26)

Versioned proportional delivery shares now persist on new reviews when the
delivery fee is known. Exact 3% commission/waiver and full-line original-delivery
refund calculators are implemented without enabling billing or payment. Full
financial allocation and final payable checkout remain pending; see
[c-01-financial-calculation-foundation.md](c-01-financial-calculation-foundation.md).

## Promotion review follow-up (2026-10-26)

The historical allocation questions above have since received product decisions.
Exact arithmetic, launch benefits, private immutable financial review estimates
and merchant-authored fixed NGN promotions are implemented. Buyers explicitly
opt in; preparation validates configuration/product eligibility and freezes
allocated discounted amounts. Commission continues to use the agreed amount
before promotion. See [merchant promotion evidence](c-01-merchant-promotions.md)
and [promotion contracts](../../commerce/merchant-promotions.md).

Remaining work is durable unpaid order/payment command state, retention rules and
cleanup, C-02 stock/payment coordination, and verified provider/tax charges before
payable checkout. Provider verification/activation is user-deferred, rather than
an unanswered commission or discount policy. Review-time estimates never lock
commission/waiver eligibility or secure stock. C-01 remains in progress.

## Local C-01 completion (2026-10-26)

The remaining local work listed in the historical checkpoints above is now
implemented: durable unpaid order/command state, atomic selected-store cart
removal, order history/detail/revalidation, cancellation/export and configurable
bounded retention. See [current completion evidence](c-01-local-flow-completion.md)
and [contracts/manual flow](../../commerce/unpaid-checkout-orders.md).

The current boundary is **implemented locally, pending only deferred live
provider acceptance and its C-02 coordination**. Unpaid state and retention are
no longer blockers. Unknown provider/tax values stay null; no paid order,
reservation, dispatch, ledger, refund or payout is claimed. The separate C-02
and transactional modules retain their own planned implementation scope.

# C-01 durable cart foundation and incoming-change review

2026-10-23. **C-01 is in progress**, not complete. Incoming Backend `ef74ca4` and
Frontend `5eb062f` were fast-forwarded from clean worktrees. See the
[incoming change review](review-local-p02-homepage.md) for concrete corrections.

## Implemented

New cookie-authorized marketplace intent lives in PostgreSQL `commerce_carts`,
isolated from legacy unvalidated cart records. `GET /api/v1/commerce/cart` returns
store groups; `PUT /api/v1/commerce/cart/items` replaces an absolute product /
variant / unit quantity with an expected cart revision; `DELETE
/api/v1/commerce/cart/items/{key}?expected_revision=...` removes only that selection.
Cart ownership comes from the browser account or a validated, unclaimed guest
cookie. Writes require CSRF. No owner, store, price or terms supplied by the client
can authorize a cart price. API responses are private and not cacheable.

Store, selection labels, exact unit conversions, availability and public quotes
come from the catalog. Accepted P-03 agreements must belong to the buyer and match
the exact original selection and quantity; accepted prices remain after catalog
repricing. Altered physical variant/unit conversion or expired/unavailable terms
require review. Cart reads recheck availability; unavailable items stay visible
for review/removal rather than being silently lost. These are previews, not stock
holds or payment authorization.

PostgreSQL row locks and cart revisions protect concurrent changes. Retrying the
same absolute quantity does not duplicate it. Guest claiming joins the same atomic
identity transaction, combines listed quantities exactly, preserves each agreement
once, moves all other selections and consumes the old guest credential. Bounds
block an overfull/overflowing merge rather than silently discarding data. New
cart write traces/counts/durations use finite `cart.write` signals without IDs,
prices or customer text.

Legacy public checkout now returns 410 rather than accepting caller-provided
totals and initiating payment outside the new workflow. The new cart creates no
order, payment or stock reservation. Legacy carts are not silently converted to
new catalog identities; mapping requires validation.

Migration `c01a487edb29c` creates the versioned cart table. A populated cart blocks
downgrade so rollback cannot erase durable purchase intent.

## Validation

- Full isolated backend/broker suite: **449 passed (39.38s)**, including eight new
  real PostgreSQL/HTTP cart tests for exact quantities, retries, stale revisions,
  concurrent writers, private-field rejection, guest claim/reuse, accepted prices,
  unavailable stock, independent store groups and cookie/CSRF transport.
- Dedicated disposable migration check passed: empty -> head; populated downgrade
  refused with data/head preserved; empty -> prior head -> head; scratch DB removed.
- Existing migration round-trip also passed with the new head.
- Frontend type-check and production webpack build passed. Reviewed lint baseline
  now has nine existing errors and one warning; no new allowances, one obsolete
  allowance removed. Selected changed-file ESLint checks pass.
- Browser suite: **15 passed (1.2m)** on the production build/current isolated HTTP
  backend, including the new wrong-selection/failed-negotiation and deep-link
  thread-switching regressions. No live AI or payment provider calls.
- Final code/configuration hashes are in c-01-cart-source-snapshot.json.

An earlier failed test fixture cleanup left synthetic source/tombstone records,
which interfered with global broker/search checks. The exact failed fixture and
its dependent records were cleaned only in `backend_verify`, and the fixture
cleanup was corrected. The full backend result above is the clean rerun; no
production/app database, service credentials or user data were reset.

## Still required for C-01

Add the buyer cart interface and agreement-to-cart action. Prepare one-store
checkout with immutable, confirmed merchandise/quantity/terms snapshots; validate
aggregate stock across units/lines and current actor/terms, handle price changes,
confirm delivery/pickup options and unresolved fees, and preserve other stores'
items. Wire the reservation/payment race protocol only through C-02 and the chosen
provider capabilities; these cart previews do not implement that protocol.

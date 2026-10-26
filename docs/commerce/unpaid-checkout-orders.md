# C-01 local checkout completion

The local journey is cart → immutable checkout review → explicit unpaid order →
private order history/detail → revalidation, download or unpaid cancellation.
Merchant pickup and seller delivery use confirmed merchant terms. Live payment,
Payluk custody and GIGL quotes remain unavailable pending the user's deferred
provider verification and C-02 stock/payment coordination.

## Submission and concurrency

`POST /api/v1/commerce/cart/checkouts/{review_id}/submit` accepts only
`{client_id: UUID}` with cookie authentication and CSRF. Buyer identity, store,
quantities, prices, eligibility and financial estimates never come from this body.
The server locks the buyer/cart, enforces review ownership and expiry, rechecks
live catalog stock and aggregate quantities, accepted agreement authority,
promotion revision/time/eligibility and confirmed fulfilment, and compares the
reviewed snapshot. Missing or mismatched private financial provenance blocks
submission. Reviews without a confirmed fulfilment method remain review-only.

One database transaction stores an unpaid order and its immutable buyer/private
terms, then removes precisely that store's selected cart keys and increments the
cart revision once. Other stores are untouched. An exception rolls back both
writes. Unique buyer/command and review constraints plus the cart lock make
concurrent retries converge on one order. A command reused for another review
conflicts. Replaying a submitted review returns its existing order without
clearing newly added cart items; cancelled/expired orders are never resurrected.

The dedicated public `MP-…` reference is generated independently of database IDs.
Raw IDs stay in transport, links and keys, never labels. Historical product/store
names and fulfilment/discount amounts come from the snapshot.

## Private order APIs

- `GET /api/v1/commerce/orders?page=1&state=all&q=…`: buyer-owned history, 20 rows
  per page, stable descending timestamp/ID order, bounded search and pagination.
  Filters: all, unpaid, cancelled, expired. Expiry is evaluated at read time.
- `GET /api/v1/commerce/orders/{id}`: the owning active verified buyer only.
  Merchants cannot read someone else's unpaid order or use it to fulfil goods.
- `POST …/{id}/validate`: rechecks frozen selections independently of the
  remaining cart. Returns current/changed/expired/cancelled, never money or stock
  authority. It does not alter saved amounts, expiry or the cart.
- `POST …/{id}/cancel`: idempotent unpaid-only cancellation; no refund, stock
  release or seller-approved paid cancellation is implied. Expired orders stay
  expired. Paid cancellation belongs to T-04, outside this C-01 slice.

All responses are private/no-store. Writes require CSRF. Buyer DTOs and UI JSON
downloads exclude commission/benefit/private financial terms. Foreign-account
lookups return unavailable. No payment credentials or provider calls are involved.

## Authority boundary

Current orders have only unpaid, cancelled and expired states. Database triggers
freeze every field except the guarded unpaid→cancelled/expired transition. No
funded/fulfillable state can be forged through these APIs. No outbox fulfilment
notification, stock hold, charge, provider wallet or payout is created.

Unknown provider fees, taxes, final net and payable total remain null. The private
financial copy retains review estimates, including the pre-promotion commission
basis and benefit observation; it is not a payment-time commission lock. The
order expires no later than its original review/agreement/promotion deadline.

Before enabling payments, C-02 must introduce the verified state machine and
stock/payment uncertainty protocol, independently revalidate this frozen
selection, obtain trusted complete fee/tax terms, reject promotion fee
shortfalls, and store separate immutable payment terms with commission/benefits
locked at confirmed payment time. This requires new explicit schema/API work;
there is no flag that turns unpaid snapshots into paid orders. Provider sandbox
acceptance is intentionally outstanding, not simulated by zero charges or an
in-memory paid path. Ledger/refund/fulfilment modules retain their own tracker
scope; this local C-01 completion does not claim those modules are implemented.

## Retention and export

Never-funded orders and expired reviews default to 30 days after their expiry.
`COMMERCE_RETENTION_DAYS` (1–365), `COMMERCE_RETENTION_BATCH_SIZE` (1–1000),
`COMMERCE_RETENTION_INTERVAL_SECONDS` (60–86400) and
`COMMERCE_RETENTION_ENABLED` configure this engineering default. Compose exposes
the matching `MP_…` variables without changing existing ports. This policy is
limited to unpaid checkout records, not financial/paid-order retention.

The dispatcher runs one bounded database-only sweep per configured interval;
parallel sweepers use `SKIP LOCKED`. Orders are deleted before their referenced
reviews. Reviews still referenced by an order, unexpired/recent records and
active carts remain intact; financial review estimates cascade through the
existing permitted parent cleanup path. Future funded records must use separate
retention rules and references; they must never join this cleanup predicate.

`python scripts/cleanup_commerce.py` previews counts/cutoff without mutation.
`--apply` commits one bounded batch using configured settings. No recipient text,
IDs or private financial values are logged. The buyer can download the private
buyer-facing JSON from order detail; the UI displays the configured cleanup date.
The default is configurable, not a statutory retention assertion. Real paid-order
and legal/audit retention remain the later financial modules' responsibility.

## UI and local verification

Buyer order cards, search, filters, detail/summary and responsive spacing follow
`Frontend/MartsPlaza-design-handoff-2026-10-24/prototype/buyer-orders.js/.css`
and the checkout patterns (source ab5923a176a330c1ee046b9f8a39c5c6b35e8c15).
Only supported unpaid states are shown; prototype receipts, paid progress,
ratings/refunds and sample records are not used. Empty/error/loading states are
real, and account-scoped queries hide stale data on service errors.

1. A merchant configures confirmed physical pickup or seller delivery.
2. A verified buyer adds products from two stores, chooses fulfilment, optionally
   applies an eligible promotion and prepares one store's review.
3. The buyer acknowledges the unpaid status and chooses **Create unpaid order**.
   That store moves into **Your orders**; the other store stays in the cart.
4. Reload, check availability and download details. The same submission cannot
   duplicate the order or remove later cart selections.
5. Cancel the unpaid order and find it using order search/filter. No money moves.

Evidence: `verification/test_checkout_orders.py`, enabled-SDK telemetry tests,
`scripts/verify_checkout_order_migration.py` and the real-service browser suite.

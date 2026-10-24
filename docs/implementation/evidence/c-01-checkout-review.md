# C-01 immutable one-store checkout review

C-01 remains in progress. This checkpoint implements an immutable merchandise review, not a payable order.

## Delivered

- Authenticated, verified buyers can prepare a review containing every cart line for one selected store. Other stores and the reviewed lines remain in the persistent cart.
- A transaction locks the buyer, cart and selected store/catalog records in a consistent order. It validates current catalog visibility, order availability, variant/unit association, quantity increments/conversions and combined stock demand across lines using the same variant.
- Displayed expected line amounts are comparison values only. Server quotes or the buyer's original accepted agreement determine all amounts. Changed listed prices, omitted lines, stale revisions and invalid ownership are rejected. Accepted prices remain valid after catalog repricing; the original selection and agreement expiry are still enforced.
- The persisted snapshot contains public names, selected quantities/conversions, source versions, applicable agreement terms and exact integer-kobo amounts. It never contains private minimum prices or model/decision internals. A PostgreSQL trigger rejects snapshot updates.
- Buyer-scoped command keys make parallel/repeated requests return the same snapshot; changed payloads under the same key are rejected. Reads are buyer-scoped. Cookie sessions, CSRF and private/no-store responses apply.
- Reviews expire after a configurable 900 seconds by default, capped by their earliest agreement expiry. This review lifetime does not modify an underlying agreement's own validity. Expired reviews remain readable as expired and never authorize payment.
- A configurable maximum of 20 active reviews per buyer bounds new review creation. Existing command replays remain available at the limit; new commands receive 429 with Retry-After. Commerce request bodies are limited to 64 KiB before parsing.
- The cart opens a named store's review page. The page shows immutable line terms, a merchandise subtotal, expiry, the unchanged-cart explanation and a return link. UI text never substitutes raw identifiers for names.
- Delivery/pickup eligibility, fees and final payable total remain unresolved. Fees and total are null, payment_ready is false, and there is no payment/order action. Reviews do not create stock holds, orders or provider requests.

## Configuration

`CHECKOUT_REVIEW_TTL_SECONDS` (60–86400, default 900) and `CHECKOUT_REVIEW_MAX_ACTIVE` (1–100, default 20) are validated server settings. Development Compose exposes `MP_` equivalents for the API. Example environment files document them. Existing host port defaults remain unchanged.

## Verification

- `.venv/bin/python scripts/run_local_broker_verification.py`: 456 passed (including 15 marketplace cart/review checks), isolated PostgreSQL, Redis 15 and verification broker.
- `PYTHONPATH=. .venv/bin/python scripts/verify_checkout_migration.py`: disposable fresh database to head; populated review blocks rollback without data loss; empty rollback to cart migration and re-upgrade pass.
- `PYTHONPATH=. .venv/bin/python scripts/verify_cart_migration.py`: fresh head, populated-cart rollback guard and empty rollback/re-upgrade pass with the new head.
- Frontend `npm run type-check` and `npm run build -- --webpack`: passed, including the dynamic review route.
- Frontend `npm run lint:baseline`: unchanged existing 9 errors/1 warning; no new findings. Changed-file ESLint and backend Ruff F checks passed.
- Browser integration: 16 passed, including review creation/reload, no payable total, no visible raw identifiers, return to unchanged cart and removal.
- Source hashes: `c-01-checkout-source-snapshot.json`; tracker evidence E-C01-003.

No live provider/model calls, charges or deployment were performed. Existing app containers are restored after resource-heavy checks; their older images do not constitute deployment of this working tree.

## Remaining scope

Guest cart entry UI, confirmed applicable fulfilment configuration/charges and final checkout/payment validation remain. DEC-12 remains open for allocation/rounding of fees and refunds; this checkpoint does not choose a financial policy. C-02 owns stock holds/reservation races. Payment/provider integrations must revalidate at their own transaction boundary; a review is never stock or payment authority. Retention/cleanup for expired reviews must be defined before launch.

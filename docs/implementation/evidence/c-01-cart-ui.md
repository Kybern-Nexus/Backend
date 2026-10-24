# C-01 buyer cart UI and accepted agreements

This checkpoint extends the durable cart foundation. C-01 remains in progress.

## Behavior

- Homepage live selections can be added to a signed-in buyer's persistent cart at their displayed minimum quantity and selected variant/unit. No synthetic products or client-supplied prices are used.
- The cart groups selections under store names, reloads persisted quantities, distinguishes listed/agreed prices, shows agreement expiry and conditions, retains unavailable selections with a review notice, and supports removal with revision checks.
- The account navigation opens `/cart`; no fake item counter is shown. Product, variant and store names are visible; raw identifiers stay in transport and React keys.
- Buyers can explicitly add an accepted PricePal agreement. The server derives its original product/variant/unit/quantity and checks ownership; the browser sends only the agreement reference and current cart revision. Replays do not multiply agreements.
- The signed-in UI does not automatically create a new guest session or overwrite a guest cookie. Existing backend guest storage and atomic account claiming remain supported; guest cart entry UX is still pending.
- Stock is secured by payment by default. Cart actions create no order, payment or stock reservation.

## Verification

- `.venv/bin/python scripts/run_local_broker_verification.py`: 450 passed, including 9 marketplace-cart checks.
- `npm run build -- --webpack`: passed, including `/cart`.
- `npm run type-check`: passed before the final conditions-display addition; final production build reran TypeScript successfully.
- `npm run lint:baseline`: passed against unchanged known findings (9 existing errors, 1 warning); full lint still fails on those existing findings.
- Changed-file ESLint, Ruff F and whitespace checks: passed.
- Browser integration suite: 16 passed, including add/reload/remove with real cookie-authenticated cart transport and no visible raw product/store identifiers.
- Source hashes: `c-01-cart-ui-source-snapshot.json`.

Checks use isolated synthetic accounts, local PostgreSQL/Redis/broker and browser infrastructure. They do not call a live model, charge a payment provider or deploy these changes.

## Remaining

Immutable one-store checkout snapshots, aggregate stock validation across cart lines, final actor/price/terms revalidation and confirmed fulfilment charges remain. The current store model does not establish delivery coverage/prices or explicit pickup availability. The UI does not invent free delivery, pickup availability or a payable total. Other stores must remain untouched when checkout is eventually created. C-02 stock holds and provider-backed payment work remain separate.

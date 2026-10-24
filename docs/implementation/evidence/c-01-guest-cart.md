# C-01 guest cart entry and browser session continuity

C-01 remains in progress. Guests can now build and manage a listed-product cart before signing in. Checkout review still requires a verified account.

## Delivered behavior

- Homepage add-to-cart works for guests. `/cart` loads persistent selections by store, supports refresh/removal, and offers sign-in/registration for checkout. The cart remains server-owned; no browser-stored owner references or caller-supplied prices are trusted.
- Browser cart-session initialization reuses an active guest cookie or the authenticated account. Present account cookies are validated before any guest path; stale/invalid account credentials never fall back to a new guest session in the same request.
- Guest tokens are HTTP-only, SameSite=Lax, Secure with the production __Host cookie name. PostgreSQL stores only token hashes. A keyed derivation from the valid signed pre-login challenge and the unique token-hash constraint make matching initialization retries/concurrent requests reuse one guest. Secrets are never returned in cart JSON.
- Browser Web Locks serialize cart initialization across tabs, including CSRF bootstrap. A per-page queue serializes requests where Web Locks are unavailable; first-use cross-tab serialization requires Web Locks. Server deduplication still applies when the signed challenge is shared.
- The legacy `/auth/create` endpoint uses the same idempotent implementation instead of silently replacing a valid guest session.
- Anonymous refresh probes without supplied account credentials return 401 without changing cookies, so they cannot erase a concurrent successful sign-in. Invalid supplied account credentials still clear account credentials while preserving an unrelated guest cookie. Password recovery/change also preserves the guest cookie. This fixes guest-cart loss during an unauthenticated reload. Explicit logout retains its credential-clearing behavior.
- Password sign-in atomically merges guest and existing account selections, clears the guest cookie and makes its credential unusable. Existing Google callback uses the same claim service; no live OAuth/provider call is performed here. Guest conversations/PricePal automation are not introduced by this cart change.
- Invalid/expired/claimed guest credentials produce an explicit unavailable state. The buyer can choose **Start a new guest cart**. This rotates browser credentials and opens an empty cart; it never deletes a claimed account's cart. Active guest carts cannot be reset through this recovery endpoint.
- A validated, configurable creation budget defaults to 20 new guests per minute per request peer. Existing guest reuse does not consume it or require Redis. New creation fails closed with 503 during Redis failure and returns 429/Retry-After when limited. Redis connections for this rare creation path close in their owning event loop; PostgreSQL remains the source of cart truth.
- Guest initialization runs synchronous database work in sequential worker calls; cart projection/commit also runs in the worker pool, keeping the asynchronous request loop available. Each request uses its database session sequentially.
- UI references use product/store/variant names. IDs stay in internal payloads/keys/routes. Cart actions do not create payment, an order or a stock hold.

## Configuration

`GUEST_SESSION_CREATE_PER_MINUTE` (1–1000, default 20) is exposed through the API's Compose configuration as `MP_GUEST_SESSION_CREATE_PER_MINUTE`. Example environment files document it. Existing local host ports are unchanged. Rate peer attribution follows the deployment's trusted-proxy configuration.

## Verification

- `.venv/bin/python scripts/run_local_broker_verification.py`: **462 passed**, including six new real-cookie guest/cart integration checks and password-reset guest-cookie preservation.
- Six focused guest HTTP cases cover valid reuse/legacy compatibility/refresh denial, parallel initialization, explicit expired-session recovery, real password login/cart merging and consumed-challenge rejection, stale account-cookie isolation, and creation-budget/Redis-failure handling.
- `MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_local_database.py::test_guest_carts_are_isolated_and_expire -q --tb=short`: **1 passed**, retaining independent-guest isolation and verifying idempotent reuse.
- Frontend `npm run type-check` and `npm run build -- --webpack`: passed. The final production build includes TypeScript validation after the final UI copy changes.
- Frontend changed-file ESLint passes; baseline lint has the same existing nine errors/one warning and no new findings.
- Ruff F checks pass for the new guest code and changed implementation files. The existing fixture-shadowing/unused-variable findings in `verification/test_identity_http.py` remain outside that clean subset.
- Browser integration: **18 passed**, including concurrent adds in two tabs, guest reload, account carryover, and explicit unavailable-session recovery. The sign-in check waits for the completed response after any CSRF synchronization retry.
- Source snapshot: `c-01-guest-source-snapshot.json`; tracker evidence E-C01-004.

Browser cleanup accepts bounded synthetic guest hashes through stdin, solely in the isolated `backend_verify` harness, to remove unclaimed test guest carts as well as linked fixtures. Credentials are not passed in command arguments or printed. No live provider calls, charges, deployment or new migration are involved in this increment.

## Remaining

C-01 still needs applicable fulfilment configuration/charges and final checkout validation. DEC-12 financial allocations are unchanged. Expired guest/review retention and cleanup policy remains a release requirement. Payment authority, holds and order creation belong to subsequent work; a cart or merchandise review does not secure stock.

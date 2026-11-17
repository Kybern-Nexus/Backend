# D-01 — identity, guest continuity and store ownership

Completed implementation, 2026-10-20. Current authentication contract:
[browser-auth v0.3.0](../security/browser-auth-v0.3.0.md).
Verification evidence: [D-01 report](evidence/d-01-identity.md).

The active backend/frontend flow now uses separate access and refresh HTTP-only
cookies, PostgreSQL session-family rotation/replay revocation, exact-origin CSRF,
same-origin API proxying and server-validated merchant rendering. Legacy bearer
routes are unmounted and JavaScript token storage removed. Defaults are 15-minute
access, seven-day rolling refresh/idle and 30-day absolute sessions.

OAuth has database-backed browser-bound single-use state, PKCE, nonce and no
automatic email account linking. Verification/reset links are one-use digests;
password/security/account status changes revoke sessions. Guest cart claim and
new session creation commit together. Realtime checks principal ownership and
current session validity. Multi-tab refresh uses Web Locks without replay grace.

A database index permits one nondeleted store per merchant. Creation and updates
are owner-authorized; merchants cannot self-verify or override suspension. The
public identity projection includes manual presence (default away), business
hours in Africa/Lagos, accepting-orders state and unverified status, excluding
owner/private fields. Later verified-store badges remain separate product work.

Migrations e64f9032a1c5 through b97c2365d4f8 add the session, security action,
OAuth, identity cart and store contracts and security-revocation trigger. A fresh
scratch upgrade, downgrade to the foundation and re-upgrade were exercised.
Downgrade removes new identity data and logs users out; it is not a data-preserving
way to return to legacy bearer authentication. Existing duplicate current stores
must be resolved before the unique index can apply; migrations do not erase them.

The remaining marketplace modules retain their own scope: exact catalog/stock
(D-02), authoritative checkout terms (C-01), notification delivery (E-05), store
experience and release/security/provider validation. See the tracker for status.

## C-01 browser guest carts

`POST /api/v1/commerce/cart/session` initializes or reuses a cookie-owned cart.
A valid account cookie takes precedence; an invalid account credential cannot
silently become a new guest in that request. Guest initialization requires CSRF
and deduplicates matching signed pre-login challenges in PostgreSQL. The legacy
`POST /api/v1/auth/create` entry point now shares this idempotent behavior.

The browser serializes initialization with Web Locks across tabs. Listed cart
selections survive reload and merge atomically on sign-in. Checkout reviews
require a verified account. Consumed, invalid or expired guest credentials require
explicit recovery through `POST /api/v1/commerce/cart/session/reset`; active guest
carts cannot be reset through that endpoint. Recovery changes browser credentials
without deleting any account cart.

Anonymous refresh probes with no supplied account credentials return 401 without
cookie changes. Invalid supplied account credentials may still be cleared, while
the unrelated guest cookie is preserved. Password reset/change also preserves it.
This avoids losing the guest cart during account-session probes and recovery.
New guest creation is rate limited; valid guest reuse remains available without
Redis. See [guest-cart checkpoint](evidence/c-01-guest-cart.md) for verification,
configuration and remaining fulfilment/retention work.

## 17 November 2026 upstream review

OAuth completion now records the exact created session on its one-use attempt
(migration `c03c20261117c`). Callback refresh is an acknowledgement of that same
active session, not another login/code exchange or an arbitrary logged-in-user
shortcut. Fixed login error codes remain safe frontend redirects. Matching email
still does not automatically link an existing account. Password/reset access is
explained on the login screen; explicit Google account linking is separate work.
Expired/reused guest cookies no longer block password/Google sign-in, and a
savepoint prevents partial guest ownership transfers if a claim fails late.

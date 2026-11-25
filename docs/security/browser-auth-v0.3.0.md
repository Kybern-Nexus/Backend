# Browser authentication — implemented contract

Version: 0.3.0. Date: 2026-10-20. Supersedes the proposed topology/lifetimes in
v0.2.0. Implementation and verification: [D-01](../implementation/browser-sessions.md).

## Credentials and authority

The browser calls relative `/api/v1/` routes on the Next.js origin. The Node route
handler forwards only approved headers/cookies to the server-only configured
`API_INTERNAL_URL`. It preserves individual Set-Cookie headers and disables shared
caching. SSR forwards only the access cookie and validates the current backend
session before rendering merchant content. No credentials enter HTML, JSON user
payloads, localStorage, sessionStorage, BroadcastChannel or authorization headers.
Client identity/role hints never authorize backend operations.

Access tokens are signed HS256 JWTs with only subject, session ID/version,
issuer/audience, issued/expiry time, random token ID and access type. Default
lifetime is 15 minutes. Refresh credentials are independent 48-byte random secrets;
PostgreSQL stores SHA-256 digests, consumption and successor linkage. Default
rolling refresh/idle lifetime is seven days; absolute session lifetime is 30 days.
Settings validate and configure lifetimes. No remember-me duration is implemented.
The database checks session and current active, verified, nondeleted account on
every authenticated request. Database failure returns a private 503, never a
cached role or bearer fallback.

Production cookies are `__Host-access`, `__Host-refresh`, `__Host-preauth`,
`__Host-oauth`, `__Host-google_link`, `__Host-guest`, all Secure, HttpOnly, SameSite=Lax, Path=/ with no
Domain. Local HTTP uses `mp_dev_*` and `anonymous_session`. Clearing uses matching
attributes. The frontend and backend must switch together; legacy bearer auth
routes are unmounted and old JavaScript token keys are deleted, never migrated.

## Rotation, CSRF and revocation

Every refresh locks its PostgreSQL session family, reloads the credential and
consumes it exactly once. Consumed credential reuse revokes the family, including
when that consumed credential has since expired. Revocation commits before the
401 response and cookie clearing. No replay grace window is accepted.

The frontend shares a refresh promise within a tab and a Web Lock across tabs. It
rechecks the session after acquiring the lock, so a second tab uses the first
tab's result. Browsers without Web Locks require sign-in when access expires.
BroadcastChannel sends only a change notification; each tab revalidates its own
server session and clears private query data.

Unsafe browser requests require an exact configured Origin (or Referer origin)
and a constant-time checked session-bound CSRF token, held only in frontend
memory. Login and guest creation use a signed HTTP-only ten-minute preauth
challenge; repeated bootstrap reuses the valid challenge to avoid tab races.
Login, guest claim and role changes issue fresh session identity/CSRF context.
A stale CSRF challenge is retried once after bootstrap; refresh is retried only
under the coordinated lock. CORS, SameSite and cookie HttpOnly are additional
controls, not substitutes for CSRF or XSS prevention.

Logout revokes the family. Password reset/change, role change, suspension,
unverification and account deletion revoke sessions, enforced by a PostgreSQL
trigger even outside the application helpers. Reactivation cannot restore them.
Security changes require authentication within five minutes; identity rotation
preserves the original authentication time and strength. Existing password
changes additionally require the current password. Google-only accounts need
fresh verified Google authentication to set their first password.

Realtime access requires the exact browser origin, valid access cookie and URL
principal ownership. The server revalidates before every notification and within
two seconds while idle. Full notification UX and production WebSocket ingress
routing remain E-05/E-07 work; a Next HTTP handler does not proxy WS upgrades.

## OAuth, recovery and guest continuity

Google initiation is a CSRF-protected POST. PostgreSQL records one-use hashed
state and hashed browser-cookie binding with ten-minute expiry. PKCE S256 and
nonce are required; Google SDK verifies issuer/signature/audience/expiry and the
application checks nonce, verified email and subject. State is consumed before
code exchange. Success redirects only to the configured frontend callback;
failures redirect to its login page with an allowlisted diagnostic code, without
tokens or raw provider errors. A successful attempt records its issued session:
a repeated callback can acknowledge that exact active session without exchanging
the code again; another session or unrelated state cannot acknowledge it. Existing matching email addresses are never linked automatically.
Owner-approved amendment, 25 November: a matching verified password account gets
a ten-minute browser-bound pending challenge, not a login session. The user
confirms the existing password and explicit Google connection under CSRF/rate
limits; identity attachment, consumed proof and the new cookie session commit
together. No email needs retyping. See [explicit linking](google-explicit-linking.md).
Live Google credentials and provider callback registration require separate
sandbox verification; tests replace only the provider exchange boundary.

Verification/reset links are random one-use credentials stored only as digests,
expire after one hour and are consumed under a user lock. Verification is POST,
not a state-changing GET. Reset revokes all sessions. Known/unknown email requests
return the same acknowledgement, including SMTP failure; acknowledgement does
not assert delivery. Email failures emit an approved diagnostic without address,
token or exception body. Durable mail delivery belongs to E-05.

Login/OAuth claim validated guest carts in the same PostgreSQL transaction as
session creation. Guest records become unusable after claim, and rollback leaves
the guest/cart intact. An expired/reused guest cookie does not prevent a valid
sign-in: its claim is isolated in a savepoint, so even a late claim failure
cannot commit partial cart/conversation transfers. Cart owner identity always
comes from the credential.
Legacy Redis-only carts are not imported during this direct cutover; new guest
and account carts use PostgreSQL. Legacy cart price fields are not a checkout
price authority; C-01 replaces that commerce contract.

## Abuse controls and deployment

Atomic Redis Lua budgets limit account attempts and coarse peer traffic; account
and peer values are HMAC digests. Redis outage fails sign-in protection closed
with 503; budget exhaustion returns 429 with Retry-After. Auth bodies are bounded
to 16 KiB by default; validation errors omit submitted inputs. Peer limits use
the socket peer, never arbitrary forwarded headers. A BFF shares that peer budget;
production ingress must separately enforce trusted real-client limits. Do not
expose the development API/listeners publicly or disable TLS validation.

Private responses use no-store/private and vary on Cookie/Origin. Production
configuration requires HTTPS browser origins and verified service TLS. CSP,
independent security assessment, edge policy, provider sandbox verification,
retention operations and capacity evidence remain release work; D-01 completion
is not a production launch approval.

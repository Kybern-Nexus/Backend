# Secure browser authentication contract

Version: 0.2.0
Date: 2026-10-20
Status: historical requirements; implemented topology/lifetimes superseded by [v0.3.0](browser-auth-v0.3.0.md)

The product owner requires secure browser authentication using HTTP-only cookies,
not JavaScript-managed JWT bearer credentials. A cookie is a transport/storage
mechanism; JWT is a token format. JWTs could be used in cookies, but that alone
does not provide CSRF protection or immediate revocation.

**Agreed implementation:** short-lived signed access tokens and longer-lived,
high-entropy refresh tokens, each in separate HTTP-only cookies. PostgreSQL session
and refresh-family records provide revocation, rotation and replay detection.
Neither token is stored in localStorage/sessionStorage. This document does not
migrate the currently running bearer-token implementation.

## 1. Session and cookie requirements

- Production session cookie: `HttpOnly`, `Secure`, `Path=/`, no `Domain`, and a
  `__Host-` cookie name where the selected deployment supports it.
- Prefer a same-origin browser API route/reverse proxy/BFF arrangement so browsers
  do not need cross-site authentication cookies. Actual topology remains to be
  selected; proxying does not remove backend authorization or CSRF requirements.
- Default recommendation: `SameSite=Lax`, compatible with ordinary top-level OAuth
  return navigation. Cross-site deployment or provider response modes require
  deliberate review; never silently switch to `SameSite=None` as a blanket fix.
- Access tokens carry only minimal signed claims (subject, session identifier,
  issuer, audience, issued/expiry times and token identifier). Validate permitted
  algorithm, signature, issuer/audience and expiry; verify session/account status.
  Token claims are not a replacement for current authorization checks.
- Refresh tokens are high-entropy random secrets; store only their digests with
  family/session identity, expiry, consumed/revoked state and successor linkage.
  Do not put bank details, private conversation data or signing keys in tokens.
- Rotate refresh tokens transactionally on every successful refresh. A consumed
  token replay revokes its family. Define strict concurrent refresh/multi-tab
  handling and avoid blanket replay grace windows that bypass theft detection.
- Refresh credentials are accepted only by the refresh flow, never as access
  credentials; access tokens cannot refresh sessions. Refresh failures clear
  appropriate cookies and never silently create a replacement authenticated session.
- Session records include principal, creation/expiry/revocation, appropriate
  authentication strength and a rotation/version mechanism. Exact absolute/idle
  lifetimes and “remember me” duration remain to be selected.
- Validate current session/account status server-side. Logout revokes the session
  and clears the cookie with matching attributes. Password reset, suspension and
  privileged security changes revoke the applicable sessions.
- Rotate session identity on login, guest-to-account transition and privilege
  elevation. Do not adopt arbitrary client-provided session IDs. Concurrent
  rotation and replay handling need explicit tests.
- Database state is authoritative. Optional Redis acceleration must not allow
  revoked sessions to remain valid indefinitely; choose revocation-consistent
  invalidation/version checks. Failure cannot fall back to trusting a browser role.
- HTTP-only prevents JavaScript reading the session secret; it does not prevent
  an XSS payload from issuing requests. XSS defenses and CSP remain required.

## 2. CSRF and credentialed requests

- Protect all browser-authenticated state changes, including logout and sensitive
  account actions. Do not perform state-changing actions through GET links.
- Validate a session-bound CSRF token on unsafe methods and check expected
  Origin/Referer as appropriate. `SameSite` is defense in depth, not the only check;
  same-site sibling domains can still be hostile origins.
- Proposed synchronizer pattern: an authenticated bootstrap/CSRF endpoint supplies
  a non-authentication CSRF value for an in-memory frontend header. The session
  secret remains exclusively in the HTTP-only cookie. CSRF-token lifetime/rotation
  and multi-tab behaviour must be designed alongside session rotation.
- Login/guest-session creation and OAuth flows need their own CSRF/session-fixation
  controls; a missing authenticated session is not a reason to leave login CSRF open.
- Where origins differ, use exact configured CORS allowlists, appropriate credential
  options, and reviewed preflight/header rules. Never use wildcard/reflective CORS
  with credentials or make the browser inject a localStorage bearer token.
- Webhooks/service clients have separate validated signature/credential contracts;
  exempting them from browser CSRF must not create an unauthenticated browser route.

## 3. Frontend, server rendering, and realtime

- Browser requests authenticate by cookie. Do not return session/access/refresh
  secrets in login JSON, URLs, rendered HTML, frontend bundles, analytics or logs.
- Replace localStorage token interceptors and client-decoded role authority with a
  minimal authenticated session/user endpoint. UI roles are presentation hints;
  every backend operation still enforces its own authorization.
- Read public storefront data through public routes. Personalized, session,
  account/cart/order/dispute/merchant responses are private and not shared-CDN cached.
- Forward cookies only to the trusted configured API in server-side rendering/BFF
  calls; never forward incoming cookies/authorization to arbitrary URLs.
- Realtime/WebSocket connections authenticate and enforce exact Origin plus
  participant/store membership. Do not put session secrets in query strings. Handle
  logout, revocation and role changes on ongoing subscriptions, not only connect.
- Re-authenticate for sensitive account/bank/privilege actions according to the
  security policy; privileged accounts require strong authentication/MFA.

## 4. OAuth and guest continuity

OAuth uses server-validated state and appropriate nonce/PKCE/provider validation,
an allowlisted callback/return destination, and safe account-linking rules. The
callback creates/rotates the browser session cookie and redirects without tokens
in its URL. Do not infer automatic account ownership just from matching unverified
email text from a provider.

Owner decision (25 November 2026): an existing password account is never linked
by matching Google email alone. A successful Google callback creates a short-lived,
browser-bound challenge; the user explicitly confirms the existing password to
connect Google and sign in. See [the implemented linking contract](google-explicit-linking.md).
Unverified local accounts are not activated by that callback.

Guest cookies also identify a server-validated principal and need secure production
attributes, expiry and fixation/abuse controls. On verified login, link the owned
guest's cart/conversation references transactionally without crossing stores or
duplicating orders/agreements. Clear/rotate guest credentials after successful link.

Development exceptions, if required for local plain HTTP, use an explicit
development-only cookie configuration/name. Production must fail validation if
secure attributes/TLS assumptions are disabled. A local convenience setting cannot
silently weaken staging/production authentication.

## 5. Migration and acceptance

The existing bearer/localStorage implementation needs a deliberate compatibility
and cutover plan. Do not leave both mechanisms accepted indefinitely for browsers.
Decide how existing browser tokens are invalidated, how stale frontend tabs recover,
and whether any actual non-browser clients need a separately scoped token interface.
Never migrate old localStorage tokens into URLs or persistent JavaScript storage.

Required verification:

1. Production cookie has correct attributes; browser JavaScript cannot read it.
2. Browser login/refresh/session responses expose no authentication secrets;
   localStorage/sessionStorage contains no access/refresh credentials.
3. Missing, forged, expired and revoked cookies fail; logout/reset/suspension
   promptly stops authorized requests and active realtime access.
4. Cross-origin unsafe requests without valid CSRF context fail, including a
   hostile same-site sibling origin; legitimate configured flows work.
5. OAuth state/PKCE/callback checks reject replay, login CSRF and untrusted return
   URLs; successful login creates a cookie without token-bearing redirects.
6. Guest account linking, session rotation, concurrent requests and multi-tab
   behaviour preserve authorized data without fixation/replay or duplicate state.
7. Access and refresh credentials are not interchangeable; invalid signatures,
   wrong issuer/audience, refresh replay and concurrent rotation fail safely.
8. SSR, CDN, logs, tracing, error handling and provider requests leak no cookie
   secrets or another user's private session data.
9. Production rejects development-insecure settings. Failure of session storage
   does not grant access or skip revocation checks.

These checks extend INV-01/INV-02 and security gate G-03. Exact session lifetimes,
deployment topology, rotation policy, CSRF details and compatibility cutoff remain
implementation decisions; HTTP-only browser authentication is already required.

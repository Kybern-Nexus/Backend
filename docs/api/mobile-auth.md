# Native authentication and shared commerce APIs

Native apps use `/api/v1/mobile/auth` with JSON requests. Browser authentication remains cookie-based at `/api/v1/auth`.

## Credentials

- `POST /login`: email, password, optional device_id and platform (`ios`, `android`, `unknown`). Passwords are preserved exactly, including whitespace.
- `POST /refresh`: refresh_token. Credentials rotate once; reusing a consumed refresh token revokes its session family. Refresh budgets are per credential plus IP, not a global empty-email bucket.
- `GET /session`: current user/session, authenticated by `Authorization: Bearer <access_token>`.
- `POST /logout`: revoke that native session.

Login and refresh return access_token, refresh_token, token_type, expires_in and user_data. Store tokens in platform secure storage. Serialize refresh calls in the client. Never log tokens. Clear credentials on an invalid/revoked credential response (401); retain them on transient 429/503/network errors, respect Retry-After, and offer retry instead of silently signing the user out. The current mobile client's broad error cleanup needs this distinction before native release.

Send Bearer credentials without cookies to shared cart, conversations, checkout and merchant APIs. Ownership and business permissions remain enforced on the backend. Financial mutations authenticate the Bearer credential before exempting that request from browser CSRF verification. Mixed cookie/Bearer requests retain browser CSRF requirements; adding a header cannot bypass them. Native apps must not use browser admin/staff sessions as a substitute for marketplace identity.

## Registration and recovery

- `POST /register`: email, password, first_name, last_name, optional phone. Returns the same generic acknowledgement as browser registration.
- `POST /resend-verification`: email.
- `POST /verify-email`: token.
- `POST /forgot-password`: email; same generic known/unknown-address response.
- `POST /reset-password`: token and hashed_password (historical field name; submit the new password over HTTPS, not a client-created password hash). Optional confirm_password is checked when supplied. Backend password strength rules always apply.

Both transports use the existing database-backed, expiring, one-use SecurityAction tokens. Links point to the configured frontend verification/reset pages and can be consumed there or through the native endpoints. There is no second legacy link format. Registration and email-request endpoints are rate limited; auth request bodies share the configured AUTH_MAX_BODY_BYTES cap, including streamed bodies.

## Security changes and role selection

Shared `/api/v1/auth/role/select`, `/role/upgrade` and `/password/setup` support authenticated native sessions. Native sessions currently originate from password verification, so their authentication strength is password. Recent-security actions retain their existing five-minute reauthentication requirement.

A native role change returns fresh access/refresh credentials alongside user_data; save both before the next request. Browser role changes continue to use response cookies. Password changes/resets and account security changes revoke both browser and native sessions. Direct SQL security changes also revoke native sessions through a PostgreSQL trigger.

Migration `m02a20261212` installs this trigger and revokes previously issued mobile sessions once, because their intervening security-change history cannot be established. Existing mobile testers must sign in again after deployment. It does not revoke browser sessions just for installing this migration.

## Verification

`verification/test_mobile_auth.py` exercises the mounted native routes, shared identity/recovery/cart/order-write paths, PostgreSQL security trigger and real Redis limiter with isolated synthetic accounts. Provider operations are blocked by verification fixtures. Device secure storage, network-retry presentation and a complete real-provider mobile checkout remain client/integration acceptance work.

# Local authentication follow-up — 2026-10-21

User reported verified/reset accounts failing password sign-in, premature navigation
to a new-password form, and Google callback 401 Google authentication failed.
The user’s read-only check established password_matches=true, verified=false,
active=true and not_deleted=true. The password was correct; the account was still
unverified. No account flags/hashes were changed or verification bypassed. The
user is testing a fresh verification link locally.

Implemented and verified:

- Confirmed frontend root cause: the old verification page rendered its success
  heading/body for every state except verifying, including error. It now renders
  separate pending/success/error views, retains actionable failure guidance, and
  reuses an in-flight verification promise across Strict Mode effect replay so a
  one-use token is not consumed twice by the same mount. It shows success only
  for email_verified=true. An invalid-token real-browser test covers this.

- Forgot-password success opens /check-email with a generic account-safe message.
  /reset-password without a token explains how to request/open a reset email;
  it does not show a nonfunctional password form.
- A new real-browser journey registers through the actual form, consumes a
  server-issued synthetic verification token, signs in, requests a reset, checks
  the email-instructions page, uses the reset link, and signs in with the new
  password. It passes against the real API/PostgreSQL and HTTP-only cookie proxy.
  Synthetic mail capture is isolated in the browser-verification harness, not a
  production endpoint. Fixtures remove their own account and capture file.
- Google token-exchange HTTP now uses the configured verified CA bundle, matching
  ID-token verification. A narrow compliance hook canonicalizes equivalent Google
  email/profile scope aliases only when their set exactly equals the requested
  scopes. Missing/unrequested scopes still fail OAuthlib validation; no global
  scope relaxation, insecure transport, state, PKCE or nonce bypass was added.
  Unit tests reproduce OAuthlib rejecting aliases and verify the narrow repair.
- Callback failures keep generic response text and add a finite X-Auth-Error header,
  forwarded by the BFF: google_client_configuration, google_code_rejected,
  google_scope_mismatch, google_tls_failed, google_timeout or google_exchange_failed.
  Safe diagnostic events log these categories without raw exceptions/codes/secrets.
  This does not establish the actual cause of the user's Google failure or prove
  a live Google exchange succeeds. A fresh sign-in attempt is required after
  rebuilding; authorization codes/state cannot be replayed for diagnosis.
- Wrong credentials/inactive/deleted accounts retain uniform 401 responses.
  After a correct password proves credential possession, an active unverified
  account receives 403/email_verification_required and is routed to an editable
  resend form. It works after refresh/lost email context and does not claim an
  email was sent until the request succeeds. Reset success explicitly indicates
  when verification remains outstanding; resetting never silently verifies an
  account. Regression coverage resets an unverified account, observes verification
  guidance, then resends/verifies and successfully signs in with the new password. Safe logs distinguish finite password/account rejection categories. A development-only interactive,
  read-only script prints account-status/password-match booleans without passwords,
  hashes or identifiers. It changes no accounts.

Verification: full isolated broker/backend suite **211 passed in 28.80s**; complete
real-browser suite **8 passed in 41.5s**; baseline browser suite **3 passed in 6.4s**.
Webpack production build and type check passed. Lint baseline passed with unchanged
13 errors/1 warning. Selected new-source Ruff F checks and diff checks passed.
No live Google provider operations or external email delivery were performed.

First browser assertion observed an expected intermediate CSRF 403; the client
retried successfully. The test now observes the final login response while still
failing on a credential 401. Build initially failed under restricted execution;
a cgroup OOM kill also increased the cumulative count 352 → 353. App containers
were paused for the build and the successful run used the required sandbox network
permissions. Build cache/standalone artifacts were removed, retaining compiled
host assets. Existing development app containers were restored afterward; their
images predate these source fixes. LOCAL-01/R-02 capacity issues remain open.

These changes are uncommitted alongside the pending P-01 slice. Earlier P-01/D-04
source snapshots remain historical evidence, not hashes of this follow-up. The local password-rejection cause is established. The user’s successful local
verification/sign-in and live Google callback are not claimed solely because
controlled tests pass.

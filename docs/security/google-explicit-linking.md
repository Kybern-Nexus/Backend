# Connecting an existing password account to Google

Owner decision, 25 November 2026: no automatic attachment by matching email.
Preserve a convenient login path with one independent password confirmation.

1. The user chooses Continue with Google on the existing login page.
2. The callback validates state, browser binding, PKCE, nonce, Google subject and
   verified email exactly as before. New Google users and existing linked subjects
   keep their normal flow.
3. A matching verified password account gets a ten-minute pending challenge.
   This does not create a session, attach an identity, or activate an account.
4. The login screen explains the connection and asks for the existing MartsPlaza
   password. The explicit action is “Sign in and connect Google”. No email needs
   retyping and no account identifier is displayed.
5. The server validates CSRF, the browser-bound challenge, current password,
   unchanged account email, the account email displayed in the form and current
   account eligibility. It serializes against
   password reset, cancellation and other confirmations, then commits the Google
   identity, consumed challenge and new cookie session together. Existing guest
   cart/claim rules still apply. Future Google sign-ins use the stable subject.

A correct Google assertion cannot activate an unverified local password account.
That account must first complete email verification/recovery. Disabled/deleted
accounts cannot connect. A different currently signed-in account cannot be
silently replaced by linking. Password recovery remains available; an expired
challenge requires restarting Google sign-in. Cancel restores ordinary password
sign-in without connecting Google.

## Transport and storage

- `GET /api/v1/auth/google/link/pending`: returns pending state and the matched
  email only to the browser holding both binding cookies; private/no-store.
- `POST /api/v1/auth/google/link/complete`: password confirmation, the expected displayed email and explicit
  acknowledgement; CSRF and the existing login rate limiter apply.
- `POST /api/v1/auth/google/link/cancel`: CSRF-protected challenge cancellation.
- The linking credential and OAuth browser binding are HttpOnly, SameSite=Lax,
  path `/`; production uses Secure and `__Host-` names. Neither is in JSON, URLs,
  localStorage or logs. Only digests of the bearer credentials are stored.
- `browser_oauth_link_intents` stores the provider subject, matched user/email,
  expiry and consumption time. Expired unused challenges can be removed; consumed
  records are retained as explicit-link audit proof until account deletion.
- The completion transaction locks the user before the challenge, rechecks expiry
  and consumption after locking, and relies on unique identity constraints.
  Repeated/uncertain submissions cannot attach again or issue another session.
- `auth.google_link_completed` logs a fixed event with existing correlation only;
  no subject, email, credential or password is logged.

Apply migration `r03a20261125b` before starting this code. Empty downgrade/upgrade
is supported; downgrade refuses to erase completed linking audit evidence.
Existing OAuth identities are not silently removed or relabelled. Review bindings
created under the old automatic-linking code and any associated password-recovery
needs before launch; this change cannot retroactively prove how they were linked.

The UI reuses the approved AuthShell/PasswordField design. This is the functional
confirmation step requested by the owner, not a claim of a separately approved
standalone design or a completed provider-live OAuth acceptance run.

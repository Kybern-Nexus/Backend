# Local registration email correction — 2026-10-21

Follow-up to D-01 after local user testing. Registration 201 acknowledges account
creation and intentionally does not disclose email delivery outcomes. The earlier
Compose defaults supplied no SMTP credentials and used port 465 without forwarding
SMTP_SECURITY, leaving STARTTLS selected. This blocked ordinary local verification.

Compose now starts pinned Mailpit 1.27.10, loopback SMTP 1025/UI 8025, cap 128 MiB.
The API defaults to its unauthenticated captured-mail transport; SMTP_FROM is
independent of authentication. SMTP_SECURITY is forwarded and supports explicit
none only outside production. Real provider TLS and STARTTLS still verify
certificates. No verification bypass, token in registration response or secret in
logs was introduced. The database schema and existing pending users are unchanged.
Existing users must request resend rather than register the same address again.

Verification: 26 email/settings tests passed; Ruff selected F and git diff checks
passed; Compose config validation passed. An isolated backend_verify registration
through the real ASGI application and loopback Redis sent a real SMTP message to
Mailpit. Its captured link verified the account, followed by successful cookie
login and authenticated session. Only that synthetic user's database rows and
captured message were removed. No external email provider was contacted. This
checks host application source with Compose Mailpit, not a rebuilt API image.
The previously recorded D-04 source/runtime snapshot predates this follow-up.

Setup and troubleshooting: docs/development/compose.md, registration/email section.
Files remain local/uncommitted with D-04; these changes are not yet on GitHub or
on the user's computer. Durable email retries remain notification-slice work.

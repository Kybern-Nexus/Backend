# E-05 local foundation evidence — 7 November 2026

E-05 is **implemented**, with production-provider acceptance outstanding. All work described here is local/synthetic. No real financial, delivery-provider or customer operations were performed. Sources are the cumulative E-05 working tree over Backend `054f658` / Frontend `bc4ec0e`.

## Implemented

- Bounded recipient-owned inbox, server-side counts/filtering, read/delete actions and safe conversation/order links.
- Versioned in-app/email preferences, persisted suppression, and the approved modal pattern. Verification/password-reset emails remain independent.
- Explicit browser permission, encrypted session-bound Web Push registration/reset, endpoint/key validation and active-session eligibility.
- Trusted reference-only offer/agreement/receipt-reminder events. Message text contains no minimum prices, bank details, private chat or summary tokens.
- Durable SMTP/Web Push attempts reserved before I/O, bounded safe retries and recovery deadlines, fenced concurrent execution and truthful accepted/uncertain/suppressed outcomes.
- Current-state validation for 24h/48h receipt-review reminders and bounded dry-run historical-intent recovery. Domain deadlines and financial authority remain unchanged.
- Content-free operator summaries/listings, dry-run recovery, timestamp checks, command idempotency and immutable audit receipts. Only definitive failures can be retried; uncertain effects cannot be blindly resent.

## Validation

- **214 checks passed in 75.79s** across notifications, receipt reminders/confirmation, finance monitoring, offers, local database, durable jobs, configuration and telemetry.
- **2 real broker checks passed in 10.64s** using a dedicated local verification vhost and real Celery worker. One verified in-app creation and duplicate redelivery; the other verified source → delivery job → worker → SMTP → Mailpit. The synthetic Mailpit message was removed after verification.
- Production Next.js webpack build passed. Focused frontend ESLint, Prettier and TypeScript checks passed.
- Real-API Chromium journey verified unauthenticated gating, inbox ownership/pagination/read counts, saved preferences, stale-edit conflict/reload, safe conversation navigation and empty unread state. Browser permission and push-service subscription responses were simulated, while cookies, CSRF, registration, encryption and reset used the real API/database. This is not external push-service or real-device acceptance.
- Migration `e05e20261107e` passed downgrade/re-upgrade on the isolated `backend_verify` database. Audit update/delete attempts were rejected by its database trigger. No developer database was migrated for this check.

## Reproduction

Use the established isolated configuration in `verification/isolation.py`. The combined pytest selection is the prior E-05 receipt suite plus `verification/test_notification_operations.py`. Real broker tests additionally require `MARTSPLAZA_BROKER_TESTS=1`, an isolated `TEST_BROKER_URL`, unique `verify.tasks.*` / `verify.dead.*` queues, and local Mailpit; never point them at a live provider or shared production queue.

Frontend build: `API_INTERNAL_URL=http://127.0.0.1:8011 npx --no-install next build --webpack`.

Browser command:

```sh
MARTSPLAZA_BROWSER_INTEGRATION=1 MARTSPLAZA_BROWSER_NOTIFICATIONS=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npx --no-install playwright test --config playwright.config.ts
```

The harness creates isolated accounts/data, blocks external provider calls and cleans up owned records. Its synthetic registration flag is confined to verification tooling; it does not enable production sending.

## Remaining acceptance

DEC-10 remains open for production SMTP sender/domain verification and a configured VAPID contact/key pair with real-device permission, delivery/display and unsubscribe acceptance. Push-service acceptance alone is not proof of device receipt or display. E-05 is not marked production verified. Additional workflow notification families, actual dashboard/alert integration and their owning runbooks remain E-07 scope.

See [notification operations](../notification-operations.md) for recovery commands and access boundaries. No notification action authorizes payment, stock changes, receipt confirmation, refunds or proceeds release.

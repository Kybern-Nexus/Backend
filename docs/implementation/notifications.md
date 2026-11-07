# Notification foundation (E-05)

## Approved channels

On 2026-11-06 the product owner approved standard browser Web Push and configurable SMTP, using Mailpit in development. In-app updates remain available independently of external channels. WhatsApp remains future scope. The production SMTP service, sender-domain verification and Web Push VAPID credentials still require configuration and operational acceptance.

## Current implementation

The recipient-owned inbox supports bounded pages (default 25, maximum 100), deterministic newest-first ordering, server-side unread filtering, account-wide total/unread counts, and a `has_more` result. The frontend consumes these pages and resets to the first page after inbox mutations. Mark-all-read updates only unread records belonging to the authenticated recipient in one database statement. Existing browser publishing endpoints remain denied.

The legacy internal email action returns `accepted` only when the SMTP adapter accepts the message, and returns HTTP 503 when the adapter reports failure. SMTP acceptance does not prove receipt, reading or delivery. This action still has no durable retry contract and is not the new event delivery pipeline.

## Persisted preferences

Authenticated GET/PUT `/api/v1/notifications/preferences` now reads and saves recipient-owned in-app/email choices. Defaults preserve existing activity delivery. Writes require the existing cookie/CSRF policy and a matching revision; stale tabs receive HTTP 409. Strict input forbids user IDs, unknown fields and string booleans. Responses are private/no-store. Routine internal notification creation and email dispatch honor the choices. Verification/password-reset mail uses its existing independent path. Disabling in-app updates suppresses new activity records, without removing existing inbox records.

The approved notifications page now has a Preferences panel with loading, retry, save and conflict-reload states. The separate browser registration controls request permission only on a user click. Saving in-app/email preferences does not request browser permission. Registration and delivery availability are reported separately; delivery remains unavailable.

Migration `e05a20261106a` adds the preference table and inbox lookup indexes. Apply migrations before running the updated application.

## Remaining implementation order

1. Complete real browser/push-provider acceptance and operational failure controls. Explicit registration/reset, encrypted storage, sender eligibility checks, terminal subscription handling and durable Web Push execution now exist; production delivery remains disabled until valid credentials/contact and acceptance are configured.
2. Extend the implemented offer/agreement event contracts to remaining domain reminder intents. Templates own public copy; event payloads contain references, not arbitrary browser-authored messages, minimum prices, bank details or private summary tokens. Authorize recipients from canonical domain records.
3. Finish operational visibility and controlled recovery for failed/uncertain deliveries across the implemented SMTP and Web Push runner. Distinguish queued, suppressed, accepted, failed and uncertain outcomes. Do not promise exactly-once email delivery after a lost SMTP response. Remove expired push subscriptions on terminal provider responses.
4. Complete browser acceptance for the implemented canonical conversation links and generic service-worker click behavior. A link never grants access: the destination must authenticate and authorize the user again.
5. Integrate the remaining reminder intents; offer-issued/agreement-accepted are now emitted transactionally. Recheck current domain state and preferences at delivery time. Notification attempts never extend deadlines or serve as verified delivery/pickup evidence.
6. Validate full browser opt-in/unsubscribe, Mailpit delivery, worker retries/redelivery and cross-account negatives; expose low-cardinality channel metrics without content or subscription secrets.

E-05 remains in progress. Reminder dispatch, operator resolution/retry controls and full broker/browser/production acceptance remain outstanding. Web Push sending is implemented and defaults off. SMTP now has bounded safe retries and explicit uncertain outcomes; it does not guarantee delivery or exactly-once effects.

## Validation of the initial slice (2026-11-06)

- Backend: `MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_local_database.py verification/test_email_sender.py verification/test_notification_publishing_boundary.py -q --tb=short` — **24 passed**, using isolated `backend_verify` and mocked SMTP. Includes stable page ordering, cross-recipient isolation, unread counts/filtering, invalid bounds, bulk read isolation, accepted/failed/suppressed SMTP outcomes, preference persistence and stale-revision conflicts, strict input, private response headers, session/CSRF enforcement and browser publishing denial.
- Frontend: `npx tsc --noEmit` — passed.
- Tracker: `.venv/bin/python scripts/update_implementation_tracker.py --check` — passed.

These checks do not establish browser rendering, production build, live Mailpit receipt or real Web Push delivery for E-05. Those remain outstanding alongside the new delivery pipeline.

Preference migration upgrade and downgrade/upgrade roundtrip were exercised on isolated `backend_verify`; no developer database was used. TypeScript passed again with the new Preferences panel. Visual/browser acceptance remains pending.

## Web Push registration slice

Migration `e05b20261106b` adds AES-GCM encrypted subscription storage. Endpoint digests support deduplication without storing the URL in plaintext. Ciphertext is bound to the row, recipient, session and endpoint digest; copied ciphertext fails authentication. GET/PUT/DELETE `/api/v1/notifications/push` use authenticated browser sessions; writes require CSRF. Registration includes a sign-in nonce obtained by GET, preventing a pending browser permission prompt from registering under a different sign-in after an account switch. Conflicting account/session ownership requires resetting the browser subscription; it is never silently reassigned.

Only one subscription is retained per browser session. Revoked/expired sessions cannot manage subscriptions. Future delivery must revalidate live session state, recipient eligibility and current endpoint allowlists, without treating the continued existence of a row as delivery authorization. Browser API permission is not independently provable by the server; registration requires the authenticated client's explicit action. Reset removes server registration first, then unsubscribes locally. Endpoint conflicts and partial cleanup errors remain visible in the UI.

Registration is disabled by default. The standard trusted push hosts are FCM, Mozilla and Apple, configurable through `WEB_PUSH_ALLOWED_HOSTS`. Only HTTPS/443 endpoints are accepted; credentials, fragments, control characters, backslashes and untrusted hosts are rejected. P-256 and authentication key material are validated. Future HTTP adapters must disable redirects and retain this endpoint validation.

Configuration (Compose equivalents use an `MP_` prefix):

- `WEB_PUSH_REGISTRATION_ENABLED=false` by default. Leave disabled until registration testing is desired.
- `WEB_PUSH_VAPID_PUBLIC_KEY`: URL-safe base64 uncompressed P-256 public key from a VAPID key pair. Preserve its private key securely for the future sender; no private key is sent to the browser.
- `WEB_PUSH_ENCRYPTION_KEYS`: secret JSON mapping key IDs to base64-encoded 32-byte AES keys. Generate separately from conversation and authentication keys; never commit them.
- `WEB_PUSH_ACTIVE_KEY_ID=v1`: active encryption key; retain previous keys while older rows exist.
- `WEB_PUSH_ALLOWED_HOSTS`: trusted operator-managed JSON array for other compatible push services.

The service worker intentionally ignores push-supplied copy and links. It shows a generic update and opens `/notifications`, whose API enforces authentication and recipient ownership. It does not cache API data. This original registration slice has now been extended by the durable Web Push delivery implementation below. UI availability reflects actual sender configuration and browser permission/registration; registration alone does not claim device delivery.

Validation of this slice: **38 focused backend checks passed**, including encryption substitution, endpoint/key rejection, session revocation, ownership conflicts, idempotent registration, cookie/CSRF enforcement and sign-in nonce mismatch. Frontend TypeScript and service-worker JavaScript syntax checks passed. New migration upgrade passed on isolated `backend_verify`. Real browser permission/provider delivery and visual acceptance remain pending.

## Durable offer/agreement SMTP delivery

Migration `e05c20261106c` adds recipient-safe inbox links and durable email delivery rows. `offers.issue` and `offers.accept` emit reference-only events in the same transaction as the offer/agreement. Duplicate business commands retain their existing idempotency; worker source-event receipts prevent replay from recreating a deleted inbox update. Event/recipient-derived delivery IDs and inbox IDs prevent duplicates within a source event.

The allowlisted worker handlers resolve participants and safe copy from canonical records. Offer updates go to the buyer; accepted-agreement updates go to the buyer and current store owner. No arbitrary recipient, amount, minimum price, chat text or summary token is included in event refs or outbound copy. In-app links point to the canonical store conversation, where cookie authentication and participant authorization remain required. The frontend allows only the implemented internal conversation-link shape and uses meaningful labels.

The DB-only consumer creates delivery work. The worker performs SMTP I/O only after reserving a delivery attempt and committing its persisted recovery deadline. Concurrent/redelivered work is fenced by a locked delivery row and attempt lease. Preferences, account activity, verified email, recipient membership and current offer validity are rechecked before sending. Stale offers are suppressed. Notifications do not change offer, reservation, receipt or financial deadlines.

States are `queued`, `running`, `accepted`, `failed`, `uncertain`, and `suppressed`. SMTP connection failures and explicit 4xx rejections receive bounded exponential retries. Explicit permanent rejection terminates as failed. Timeout/disconnect/unknown exceptions and expired in-flight reservations become uncertain and do not automatically resend. A stable Message-ID assists investigation but is not an exactly-once guarantee. Accepted means SMTP acceptance, not buyer receipt or reading. Uncertain/failed states currently require operator investigation; no automatic reconciliation or operator retry UI is claimed.

Configuration uses `NOTIFICATION_EMAIL_MAX_ATTEMPTS` (default 4), `NOTIFICATION_EMAIL_LEASE_SECONDS` (300), and `NOTIFICATION_EMAIL_RETRY_SECONDS` (30), with Compose `MP_` equivalents. The I/O timeout must remain below the lease. Existing SMTP host, sender, security, authentication and CA settings apply. The shared dispatcher promotes persisted retry/watchdog deadlines; the existing Celery worker consumes `notifications.*` jobs. Low-cardinality `notifications.email` spans/count/duration retain explicit outcomes and drop recipient/endpoints from metric labels.

Validation (2026-11-06): **133 focused tests passed** across notifications, SMTP, offers, local database, push registration, durable outbox, configuration and telemetry. Tests cover source rollback, duplicate/redelivered work, concurrency, safe retries, exhaustion, interrupted-call recovery, preference changes, stale offers and canonical recipients. Offer-fixture cleanup now removes its own notification work, preserving global outbox assertions. A persisted retry was promoted into the outbox, consumed, and completed successfully. TypeScript passed. The migration passed downgrade/upgrade on isolated `backend_verify`; its downgrade refuses to discard existing delivery records. A synthetic message sent through the new SMTP adapter was accepted and found in local Mailpit. This transport check does not establish a broker-to-browser flow or external SMTP delivery.

Latest focused verification command:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_notification_delivery.py verification/test_notification_smtp.py verification/test_offers.py verification/test_local_database.py verification/test_email_sender.py verification/test_notification_publishing_boundary.py verification/test_push_subscriptions.py verification/test_durable_jobs.py verification/test_settings.py verification/test_telemetry.py -q --tb=short
```

Local validation required sandbox access to loopback test services. Deploy migrations and compatible workers before the API begins producing the new event types. Existing deployment/build/browser evidence from earlier modules does not validate these E-05 changes.

## Durable Web Push delivery

Migration `e05d20261106d` adds per-source-event, per-subscription push delivery rows. The source consumer selects active, unexpired browser sessions and recent registrations; the send runner checks them again before reserving an attempt. User activity, current participant authorization, valid offers and subscription state are rechecked. Reset removes the subscription and suppresses queued work while retaining delivery history. Configured subscription maximum age defaults to 90 days.

The shared runner handles `notifications.push` with the same committed lease, persisted deadline, concurrency fencing, bounded retries and explicit uncertain outcome policy as SMTP. Push-specific attempt/lease/backoff settings are independent. HTTP 2xx means push-service acceptance, never proof of device receipt or display. 429/5xx retry within the configured budget; other permanent responses fail. 404/410 suppress the delivery and remove the subscription only if its update timestamp still matches the attempted subscription, protecting renewal against late responses. Transport ambiguity does not blindly resend.

`pywebpush` performs standard aes128gcm encryption and VAPID signing. Both production and development hash-locked dependencies include it. The adapter sends only a fixed generic update payload. Every request revalidates trusted HTTPS endpoints; redirects are disabled and TLS/CA validation remains enabled. A mismatched VAPID key pair or invalid contact fails closed. VAPID private keys and encrypted endpoint material are not logged or put into event/metric payloads. Notification spans preserve the persisted source trace parent and use bounded channel/outcome metrics.

Actual sending defaults off through `WEB_PUSH_DELIVERY_ENABLED`. Configure a matching URL-safe raw P-256 private/public key pair, `WEB_PUSH_VAPID_SUBJECT` contact, and the separate AES encryption keyring. Registering new browsers also requires `WEB_PUSH_REGISTRATION_ENABLED`. Other settings: `WEB_PUSH_TTL_SECONDS` (3600), `WEB_PUSH_SUBSCRIPTION_MAX_AGE_DAYS` (90), and `NOTIFICATION_PUSH_MAX_ATTEMPTS` / `NOTIFICATION_PUSH_LEASE_SECONDS` / `NOTIFICATION_PUSH_RETRY_SECONDS` (4 / 300 / 30). Compose equivalents use `MP_` prefixes. Disabling sending suppresses pending work; it does not queue an unlimited catch-up backlog.

For local setup, generate private keys once:

```sh
.venv/bin/python scripts/generate_web_push_config.py --subject mailto:YOUR_MONITORED_CONTACT
```

Replace the placeholder with your real monitored email address. This creates ignored `.env.push` with owner-only permissions, refuses overwrites, and prints no secrets. Preserve it across restarts; replacing VAPID keys requires browser re-registration and removing encryption keys can make older subscriptions unreadable. Then use both configuration files:

```sh
docker compose --env-file .env.compose --env-file .env.push -f compose.dev.yaml up -d --build
```

Apply migrations and start compatible workers before producing new events. A secure browser context (HTTPS or localhost), supported Web Push browser, user permission and reachable push services are required. Apple/platform-specific installation requirements still need real-device acceptance. A running worker, dispatcher and broker are needed for durable delivery. Provider acceptance is not proof that an operating system displayed the notification.

Validation: real-library encrypted requests were intercepted at the network boundary, decrypted with a synthetic browser key and verified to contain only the fixed generic payload. Redirects/TLS settings, status outcomes, VAPID mismatch, session/idle/subscription expiry, reset, late-410 renewal protection, deduplication and retry backoff were tested without contacting real push services. The private key generator produced a valid key pair and refused overwrites. The migration passed empty-table downgrade/re-upgrade on isolated `backend_verify`; it refuses to discard existing push delivery records. Frontend TypeScript passed. Real-device notification display, external push-service delivery and full broker/browser acceptance are still pending.

## Receipt-review reminder delivery

The existing commerce reminder recorder now emits `notifications.receipt_reminder` atomically with each eligible immutable 24-hour/48-hour intent. A deterministic source-event ID prevents duplicate publication. The worker routes this event through the same in-app, SMTP and Web Push pipeline. Source refs contain only reminder/order IDs. Reminder copy asks the buyer to review received items, confirm only what was received and report problems from the order; the in-app link opens the authorized order page.

Both notification creation and external-send reservation recheck the canonical buyer/order, verified handover, reminder due time, original confirmation deadline, payment/cancellation blockers and currently unconfirmed/unheld quantities. Confirmed orders, fully held/disputed items and expired review windows do not generate new prompts. Partial holds leave eligible remaining items reviewable. A reminder never extends a deadline, confirms a receipt, releases funds or settles a dispute. The immutable domain intent retains its historical `awaiting_notifications` label; actual channel acceptance/failure lives in the delivery records, not that label.

Historical valid intents created before this wiring can be recovered in bounded batches. Preview first:

```sh
python -m api.modules.notifications.reminders --limit 100
python -m api.modules.notifications.reminders --limit 100 --apply
```

Run in the configured Backend runtime. The default is read-only and reports counts, not private content. Apply locks candidate rows with skip-locked semantics and emits only missing source events; repeat until no eligible intents remain. Expired windows and originally suppressed intents are excluded. Current domain state is checked again when work is consumed/sent, so recovery cannot revive a completed review. An existing failed/dead source event is not silently replaced: use reviewed outbox recovery procedures.

This slice needs no additional migration beyond the existing E-05 schema. Other workflow reminder families are planned in E-07. E-05 still requires operational failure/uncertain controls and full broker/browser/real-device foundation acceptance.

Scope clarification: E-05 acceptance requires reusable deadline/reminder contracts; the receipt-review integration demonstrates that contract against real domain state. Completing every workflow family belongs to E-07, whose tracker next action now explicitly carries that integration work. This is not a claim that unimplemented workflow notifications are complete.

Receipt integration evidence (2026-11-06): **203 combined checks passed in 50.81s**, including receipt reminders/confirmation, finance monitoring, Web Push, SMTP, offer/domain behaviour, notification ownership, outbox retry and telemetry. The focused receipt/reminder slice passed 13 checks; frontend TypeScript passed. Coverage includes deterministic publication, rollback, buyer-only order links, no ledger movement or deadline changes, suppression before source consumption and external delivery, full-dispute holds, first/final stages, future/expired windows, tampered order refs and idempotent read-only/apply recovery. This establishes the reusable reminder contract (E-05 criterion 3), not full browser/broker/real-device acceptance.

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_notification_reminders.py verification/test_receipt_reminders.py verification/test_receipt_confirmation.py verification/test_finance_monitoring.py verification/test_web_push_delivery.py verification/test_notification_delivery.py verification/test_notification_smtp.py verification/test_offers.py verification/test_local_database.py verification/test_email_sender.py verification/test_notification_publishing_boundary.py verification/test_push_subscriptions.py verification/test_durable_jobs.py verification/test_settings.py verification/test_telemetry.py -q --tb=short
```


## Operational visibility and controlled recovery

Migration `e05e20261107e` and the trusted `api.modules.notifications.operations` CLI add bounded content-free summaries/listings, dry-run previews, timestamp-checked recovery, command-idempotent retries of definitive failures and an immutable operator audit. Uncertain sends may only be suppressed after review; they cannot be blindly resent or relabeled as accepted. See [notification operations](notification-operations.md) for commands, boundaries and incident guidance. This is server-operator tooling, not an authorization grant for ordinary browser users.


## Local foundation completion — 7 November 2026

The provider-independent E-05 implementation is complete and marked **implemented**, with evidence in [the foundation report](evidence/e-05-foundation-2026-11-07.md). Validation includes 214 combined backend checks, two real RabbitMQ/Celery checks (including queued SMTP to local Mailpit), production frontend build and a real-API browser journey. Browser push permission/service responses were simulated; real-device/provider acceptance is still open under DEC-10. The operations runbook now covers safe investigation, audited failed-send retries and no-resend handling of uncertain effects. E-07 retains the remaining workflow families and full dashboard/alert integration.

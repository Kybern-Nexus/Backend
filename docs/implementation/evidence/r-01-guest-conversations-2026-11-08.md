# R-01 guest negotiation acceptance — 8 November 2026

Candidate: Backend base `e035528`, Frontend base `a092168` (final frontend `019d4ce`), plus the guest
continuity changes committed with this report. `r-01-guest-source-snapshot-2026-11-08.json`
identifies exact functional file hashes; earlier R-01 evidence is historical.

## Implemented boundary

Anonymous customers can open a store conversation, send encrypted messages,
start independent product negotiations and receive valid offers without a fake
user account. Verified login atomically carries cart and conversation ownership
into the account. Existing relationships are presented as one store thread while
original conversation/author IDs and ciphertext remain unchanged. Registration
and email verification return buyers to the conversation through a strictly
validated internal navigation hint. Account-only summary acceptance, orders,
financial authority and merchant controls retain their authentication boundary.

See `../guest-conversations.md` for schema, transport, CSRF/abuse controls,
claim receipts, expiry/replay fences, model budgets and deployment ordering.

## Verification environment and commands

All data is synthetic: loopback backend_verify PostgreSQL, isolated Redis DB15,
dedicated RabbitMQ verification vhost, real Elasticsearch/Mailpit and production
Next.js with Chromium. No live provider, real funds or production account calls.
Browser and backend suites run sequentially against the shared verification DB.

- `.venv/bin/python scripts/run_local_broker_verification.py`: initial full
  implementation run **1,223 passed, no skips, 312.81s**. Final full rerun
  after account-lock ordering/bootstrap offload: **1,223 passed, no skips,
  307.23s**. This also ran after browser-fixture cleanup.
- `.venv/bin/python scripts/verify_guest_conversation_migration.py`: disposable
  database backfill, five foreign keys, downgrade/reupgrade and populated-guest
  downgrade refusal. Final replay is recorded below.
- Production `npm run build -- --webpack`, TypeScript and focused ESLint/Prettier.
- Existing ordered real-API browser suite: **33 passed in 5.3m**. This preceded
  the final account-lock/bootstrap hardening and modal listener cleanup; affected
  guest/web/notification/SEO journeys were rerun on the final production build.
- `MARTSPLAZA_BROWSER_INTEGRATION=1` with each phase flag and
  `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium`, using
  `npx --no-install playwright test --config playwright.config.ts`.
- `node scripts/conversation-return.test.mjs`: validates allowed conversation
  paths and rejects external/arbitrary/duplicate/tampered navigation hints.

The nine guest API tests cover isolation, expiry/stale account cookies, CSRF,
immutable claims, exact ciphertext preservation, competing claims/rollback,
registered-only idempotent acceptance/reservation, alias model-call accounting
and Redis denial with no appended message. Browser journeys additionally prove
shared cart/chat cookie identity, actual offers/history after existing login,
Escape dismissal and fresh registration → verification → role selection → chat.

## Defects found and repaired

The first browser attempt exposed synchronous exclusive guest reads blocking
the API event loop. Reads now take compatible shared proof locks and blocking
database operations run in the thread pool; writes/claim remain serialized.
The final account-before-participant lock order matches login and reservations.
A PostgreSQL bigint SUM returned Decimal; aggregate activity versions are now
explicit integers before model payload serialization.

Two dispatcher failures in an earlier full run came from orphaned synthetic
support-notification sources left by a previous browser fixture. Cleanup now
includes those staff sources and guest-owned conversation/work records. Only
orphaned synthetic rows in backend_verify were removed; assertions were retained.
The subsequent full broker suite passed without skips.

## Rollout and remaining gates

Apply migration `r01a20261108a` before deploying compatible API/workers/frontend.
Preserve the existing Compose ports. The development containers were not rebuilt
or represented as deployed by these host-source checks. Do not run guest
producers with old account-only workers. Downgrade deliberately refuses to discard
guest history; use a reviewed retention/export or roll-forward plan.

R01-F01 is locally repaired. D-01 and its previously verified dependent chain can
restore local verification with this evidence and retained module acceptance.
R-01 remains in progress: real partner custody/refunds/delivery, live OAuth,
configured-model quality/cost, real-device notifications, manual accessibility
and production operations remain separate evidence gates. Existing purchase
history completeness remains unknown where its source is not qualified; this
change does not invent loyalty signals or disclose other stores' private chats.

## Final affected browser results

On the final production build: web quality **4 passed (46.6s)** across 320px,
390px and 1440px; notification **1 passed (22.3s)**; SEO **2 passed (13.1s)**;
guest/cart/account journeys **2 passed (28.4s)**. Automated axe checks reported
no violations in the measured pages, but incomplete/manual checks are not cleared.
TypeScript, focused ESLint/Prettier and the two navigation-policy tests passed.
The final disposable migration replay passed, including the exact protected
downgrade error rather than accepting any database exception as success.

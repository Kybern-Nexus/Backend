# P-02 durable replies and UI — 2026-10-21

Status: **in progress**. Adapter/context acceptance and controlled safe-response
acceptance have passing evidence. Live provider quality, richer natural responses
and production operational follow-up remain. This increment follows
[the foundation checkpoint](p-02-foundation.md); it does not rewrite that history.
See [current protocol/configuration](../../pricepal/conversation-model-v0.1.0.md)
and [source snapshot](p-02-replies-source-snapshot.json).

## Implemented behaviour

Eligible buyer messages atomically persist the encrypted message, a queued turn,
an ID-only outbox event and a recovery deadline. The existing consumer remains
database-only. Celery invokes the bounded model phase after the consumer commits,
then a fresh transaction fences and commits the public decision/offer and
encrypted, explicitly attributed PricePal reply together. Turn state separately
records reply completion; the outbox receipt records dispatch completion.

Only validated interpretation proposals enter this phase. Wording is currently
server-controlled and built from approved public outputs. No free-form model
prose, minimum prices, audits or inferred seller permissions enter buyer replies.
Valid lower seller offers are preserved. Publishing a PricePal offer preserves
its decision's concession memory; a repeated bid does not buy another discount.

Explicit readiness and waiting controls remain outside model authority. A clear
acceptance offers a summary-review action; the buyer still checks and submits the
P-03 acceptance confirmations. Plain “Okay” clarifies even when a synthetic model
misclassifies it as clear acceptance. No conversation action creates an agreement,
order or stock reservation automatically.

Concurrent/duplicate deliveries produce one call/reply/action. A crash after
interpretation reuses the saved result; a crash with unknown provider outcome
falls back after the durable deadline, without rebilling. A failed reply or offer
write rolls back partial decisions/offers. Seller takeover, intervening activity,
changed source terms and buyer-account revocation suppress pending work.
Fresh row locking prevents stale prechecks from overwriting completed replies.

UI uses store/product/variant names, distinct PricePal attribution, queued/skipped
states, unavailable text and a summary-review action. Both API and worker inherit
server-only model configuration. Chat processing is independently disabled by
default with `PRICEPAL_MODEL_CHAT_ENABLED=false`; a smoke-test key does not
activate the conversation producer.

## Executed validation

- `.venv/bin/python scripts/run_local_broker_verification.py`: final **398 passed
  in 58.31s**, including real broker delivery, account/control races, concurrent
  invocation/reply handling, interrupted recovery, transaction rollback,
  concession memory through offer publication, strict extraction/usage parsing,
  finite telemetry and no unapproved reason disclosure.
- Frontend `npm run type-check`, selected ESLint checks for the two conversation
  components and browser scenario source, and
  `NODE_EXTRA_CA_CERTS="$CODEX_PROXY_CERT" npm run build -- --webpack` passed.
- `MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e`:
  final **13 passed (1.9m)** against the production build and isolated HTTP API.
  The new scenario covers an attributed response, an intentionally misclassified
  “Okay” being clarified, summary review with unchecked consent and no agreement,
  hidden internal identifiers, and an honest unavailable response.
- `PYTHONPATH=. .venv/bin/python scripts/verify_dialogue_migration.py` passed:
  disposable empty -> head -> P-03 head -> head. Checks include the invocation
  ledger, usage columns, activity trigger, queued-turn table and explicit PricePal
  author constraint. Scratch database removed. Isolated DB head is
  `p02d265cb907a`; downgrade intentionally refuses to relabel existing assistant
  messages to fit the old author constraint.
- Selected backend Ruff F checks, whitespace and tracker checks passed.
  Existing frontend repository-wide lint baseline is outside this result.

Browser validation initially caught overlapping consent labels; the offer-specific
label now has a distinct name. Another initial failure parsed diagnostic JSON and
the fixture result as one JSON object; the harness now reads its final result
line, matching the existing seed helper. A cloud environment restart interrupted
one browser run; final verification was rerun after readiness. Final pass above
uses the corrected source. The normal cloud application containers were restored
with their existing images after resource-sensitive build/browser checks.

No live AI requests or charges were made. Browser conversation cases use a fixed,
synthetic model with real persistence and public HTTP/UI paths; they do not prove
Gemini quality. No credentials were added or committed; custom Compose ports were
preserved. No images were deployed and no commit/push was performed.

## Remaining P-02 work

Run an intentional live synthetic provider smoke check and a broader realistic
English/Pidgin/quantity/acceptance/injection evaluation corpus. Develop richer
grounded responses beyond the current controlled wording, including product
questions and confirmed same-store preference suggestions. Define invocation
retention, reconcile configured cost estimates with provider billing, and finish
usage/turn-backlog dashboards and alerts before production activation. Free-tier
development uses synthetic chats; customer processing has the separate documented
data-use decision. P-02 must not be marked fully verified from this checkpoint.

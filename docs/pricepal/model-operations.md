# Marts model operations

## Natural replies (3 December 2026)

Marts uses the configured provider for both intent extraction and buyer-facing wording after
backend decision preview. See [natural conversation](marts-natural-conversation.md)
for the authority boundary, overbid behavior, cost impact and acceptance scenarios.
Successful turns can consume two independently budgeted calls; the existing call
limits count requests, not conversations. Missing/failed writing uses a valid
backend response. Existing keys/settings activate writing automatically after
API/worker redeployment; previous replies remain unchanged.

## Local setup

Gemini 3.1 Flash-Lite is primary; Groq GPT-OSS 20B is the optional independently
budgeted fallback when its key is configured. The development Compose configuration enables
chat processing when a server-side key exists. Missing keys safely disable the
assistant and create no model turns or charges; the API still starts. Existing
ignored Compose files override checked-in defaults, so set these explicitly in
`.env.compose` (never commit the file):

```dotenv
MP_PRICEPAL_MODEL_PROVIDER=gemini
MP_PRICEPAL_MODEL_NAME=gemini-3.1-flash-lite
MP_PRICEPAL_MODEL_CHAT_ENABLED=true
MP_PRICEPAL_MODEL_API_KEY=your-key-here
```

Create the key in Google AI Studio and check the project's tier, supported model,
quotas and data-use terms. Use synthetic conversations on the free tier; use an
appropriate paid project/terms before sending customer conversations. Adding the
key with chat enabled activates calls on eligible new buyer messages. Never put
it in a `NEXT_PUBLIC_` variable or send it to the browser.

From Backend, rebuild and apply migrations, then recreate services:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml --profile app --profile search --profile observability build api
docker compose --env-file .env.compose -f compose.dev.yaml --profile app --profile search --profile observability run --rm migrate
docker compose --env-file .env.compose -f compose.dev.yaml --profile app --profile search --profile observability up -d --force-recreate api worker dispatcher
```

Use all three profiles here: the app profile includes an indexer that depends on
Elasticsearch. For first-time stack setup, follow [development Compose](../development/compose.md).
The image is shared by API/worker/dispatcher. The frontend is unchanged in this
increment; build it separately if you have not pulled the earlier UI checkpoint.
Use a buyer account to open a product negotiation with an assistant-controlled
store, send a price question, then inspect the attributed PricePal reply and offer.
Acceptance still requires reviewing the deal summary and explicit confirmations.
A normal unscoped store chat does not invoke this product-negotiation assistant.

For source-host execution use the corresponding unprefixed `PRICEPAL_MODEL_*`
variables in ignored `.env`. Base settings keep chat off unless enabled; the
checked-in development example and Compose defaults enable it subject to a key.
The synthetic live evaluator runs from source with the host virtualenv, not from
inside the runtime image (which deliberately excludes development scripts):

```sh
.venv/bin/python scripts/evaluate_dialogue.py --live-synthetic --limit 19
```

It uses invented data only, has no retries and caps its pessimistic run reservation
at the lower of $0.10 and the configured daily budget. It does not consume the
application's shared database budget; its cost is separate. This is not a billing
hard cap or a production quality certificate. No live model validation was executed
in the cloud because no key was configured.

## Budget and billing

Defaults: 100 calls/day, $1/day in conservative reservations, ten global calls/minute, six buyer calls/minute,
30 store calls/minute and four concurrent calls across workers. Admission is
serialized in PostgreSQL, independent of worker process count. Duplicate message
processing does not reserve or bill twice. Timeout/failure reservations are not
refunded because the provider may already have charged for the request.

Each invocation snapshots configured input/output rates. Usage estimates include
reported thinking tokens at the output rate. Missing tokens or historical rates
remain unknown; estimates use call-time rates, never today's substituted rates.
These are application controls and estimates, not a provider billing guarantee.
Other callers sharing the same Google project, currency changes, price changes,
credits, unreported usage and mismatched configured rates can affect the invoice.
Set provider-side quotas and budget alerts as an additional control.

The Grafana **MartsPlaza PricePal usage** dashboard shows reservations and estimates
separately, unknown usage, active calls, queued turns and the failure circuit.
Prometheus warns at 80% of either daily allowance, unknown usage, missing telemetry,
prolonged queued turns and an open failure circuit. Alert delivery requires the
operator's Alertmanager receiver configuration; local rules alone do not notify people.

For an aggregate report from source (same database settings as the worker):

```sh
.venv/bin/python scripts/pricepal_usage.py
.venv/bin/python scripts/pricepal_usage.py --day 2026-10-21 --provider-invoice-microusd 100000
```

The optional invoice comparison is diagnostic: investigate date/project scope,
external calls, missing usage, credits and price changes before reconciling.
It does not assert that the supplied invoice amount is correct. No customer text,
individual IDs, credentials or raw provider output appear in reports/metric labels.

## Provider failures

Five admitted calls ending unavailable inside a rolling 60-second admission window
pause new calls to that provider/model until the count drops below the threshold.
The limit/window are configurable. Failed schema/transport/timeout calls count;
ordinary seller control changes and budget rejection do not. No automatic retry,
provider switch or paid fallback occurs. Buyers receive the existing honest
unavailable message and can use offer controls or ask the seller.

Inspect provider health, quotas, key/project configuration, timeout and structured
output compatibility. Do not raise budgets or repeatedly replay messages to mask
an outage. Setting `MP_PRICEPAL_MODEL_CHAT_ENABLED=false` stops new assistant work
and suppresses pending inference; `MP_PRICEPAL_MODEL_PROVIDER=disabled` also
selects the disabled adapter. Recreate API and worker to apply changes.

## Delayed turns

Check worker/dispatcher heartbeats, broker connectivity, persisted recovery
work and database health. Queue delay over 60 seconds and missing usage telemetry
have alert rules. The invocation ledger distinguishes active calls from expired
unresolved calls. Unknown provider outcomes keep their reservation and never
trigger a second paid call for that message. Recovery resolves the buyer-facing
turn through a safe fallback rather than assuming the model succeeded.

## Retention

The dispatcher redacts completed invocation-result JSON after 90 days by default,
in batches of at most 500 per metrics interval; configurable range 7–365 days.
Pending turns and unresolved calls are excluded. This clears extracted proposals
and public listing excerpts, not the encrypted store conversation itself.

Non-rebillable ledger tombstones, scope keys, rate snapshots and token/accounting
columns remain. Deleting those rows could allow an old message to bill again.
This is result-payload retention, not a complete personal-data deletion policy;
accounting/dedupe tombstone retention and account-erasure handling still need a
separate platform policy before production launch.

Manual single-batch execution from source:

```sh
.venv/bin/python scripts/pricepal_usage.py --prune-results
```

## Grounded product questions

The model receives at most 3,000 characters of the public product description.
It may select an exact excerpt of up to 500 characters. The server checks that
excerpt against the current listing before proposing and again before replying.
Replies attribute it to the seller's listing; they do not independently certify
merchant claims or create prices, delivery promises, agreements or stock holds.
Absent/unsupported information asks for clarification. Relevance and naturalness
still need live language evaluation; exact-source checking alone cannot establish
that a quoted passage answers the buyer's question.

## Diagnose unavailable replies (3 December 2026)

The buyer fallback does not itself prove a network problem or rate limit. Check
aggregate usage and the `dialogue.failure` event in the dialogue worker. The event
exports only an allowlisted stage and reason; it never exports provider response
bodies, prompts, keys, buyer identifiers or private pricing.

From the EC2 integration directory, after reproducing with a **fresh** message:

```sh
docker compose --env-file .env.integration -f compose.integration.yaml logs --since 10m --no-log-prefix worker-dialogue 2>&1 | grep -F '"event": "dialogue.failure"'
```

- `buyer_rate_limit`, `store_rate_limit`, `global_rate_limit`: local rolling-minute
  admission limits; no provider call was made for the denied request.
- `daily_call_limit`, `daily_budget`, `concurrency_limit`, `provider_circuit_open`:
  other application admission controls, not evidence of a provider HTTP 429.
- `provider_rate_limited`: Gemini returned HTTP 429. Its own quota may differ
  from MartsPlaza's configured limits.
- `provider_timeout`, `provider_network_error`, `timeout`: transport or outer
  deadline failures; do not automatically resend a potentially charged request.
- `provider_authentication`, `provider_model_unavailable`,
  `provider_request_rejected`: check key/project access, configured model and
  request compatibility respectively. No raw provider error is retained.
- `provider_output_truncated`, `provider_content_blocked`, `invalid_output`:
  a response could not be used; this is distinct from connectivity.
- Writing validation failures retain their bounded reason and use the authorized
  fallback. An unavailable **writing invocation** does not necessarily mean the
  buyer received the generic unavailable message.

New failed invocations retain `failure_reason` in the existing internal JSON
result. The aggregate usage report includes `failure_reasons`, current `limits`
and `calls_last_minute`. Old failures without a recorded reason appear as
`unknown`; do not retrospectively label them rate limits. Admission denials have
no billed invocation row, so worker diagnostics are needed to identify them.
Historical aggregates and later snapshots cannot rule out a past short-window
limit. No limits, keys, pricing rules or retry behavior changed in this repair.

Non-success provider responses now also include a bounded numeric `status_code`
in `dialogue.failure`. In particular, `provider_unavailable` with `503` identifies
an unavailable generation route; it is distinct from HTTP `429` rate limiting.
It does not establish a provider-wide outage. Retrying a billable generation call
requires separate budget admission; the current implementation still makes no
automatic retry or model switch. Persistent 503 responses need provider recovery
or an explicitly tested model/configuration change.

## Independent provider fallback

See [Marts provider failover](provider-failover.md) for the Groq key settings,
configuration/deployment steps, routing and shared quota rules, privacy controls and
live acceptance checklist. `scripts/pricepal_usage.py` now includes per-provider
attempt/reservation totals. Routed turn coordination is not counted as a model call.

## Rejected provider output

`invalid_output` can now include a safe `output_issue` field. Known values include
`json`, `shape`, `bounds`, `duplicate_key`, `contract`, `envelope`, `usage`, and
`field_intent`, `field_price_text`, `field_evidence_text`, `field_price_basis`,
`field_certainty`. Inspect these with the same dialogue worker log command; never
log response bodies or credentials to diagnose a field failure. Historical records
without the field remain unclassified. A successful deployment and synthetic test
do not establish that a particular historic rejection had the same cause.

Provider transport validates typed extraction and drops only irrelevant optional
fields before constructing a strict internal interpretation. This avoids rejecting
valid intent because the provider populated an unused nullable field. Actual price
and product-evidence grounding, extra-field rejection and financial authority guards
remain enforced. Revised maximum budgets are offers; explanation requests preserve
the current offer without issuing or accepting another deal.

If Gemini is persistently returning 503, the existing server settings can prefer
the configured Groq key without a code change:

```dotenv
PRICEPAL_MODEL_PROVIDER=groq
PRICEPAL_MODEL_FALLBACK_PROVIDER=gemini
```

Recreate the containers after changing the ignored server environment. Keep both
keys server-side. Local Compose uses the `MP_`-prefixed equivalents. This changes
provider priority; it does not bypass shared limits or guarantee provider uptime.

# Marts provider failover

Marts uses Gemini first and Groq's `openai/gpt-oss-20b` as an independent fallback.
Both interpret buyer messages and write natural replies. The backend continues to
own prices, stock, seller authority and deal acceptance. Changing providers does
not give a model access to private minimum prices or permission to complete deals.

## Configure the key

Create a Groq API key at https://console.groq.com/keys. Keep it server-side, out of
Git and browser variables. Enable Zero Data Retention in Groq's data controls
before sending customer conversations; review your account's current data terms.
Only the existing bounded, store-scoped public conversation context is sent.

For the deployed API, add these to `/opt/martsplaza-integration/.env.integration`:

```dotenv
PRICEPAL_MODEL_PROVIDER=gemini
PRICEPAL_MODEL_FALLBACK_PROVIDER=groq
PRICEPAL_MODEL_GROQ_API_KEY=<your-Groq-key>
PRICEPAL_MODEL_GROQ_NAME=openai/gpt-oss-20b
PRICEPAL_MODEL_GROQ_BASE_URL=https://api.groq.com/openai/v1
PRICEPAL_MODEL_GROQ_MAX_OUTPUT_TOKENS=1024
PRICEPAL_MODEL_TURN_TIMEOUT_SECONDS=30
```

Retain the existing Gemini key in `PRICEPAL_MODEL_API_KEY`. Direct local Python
uses these same unprefixed settings in its ignored `.env`. Local Docker Compose
reads the **`MP_`-prefixed equivalents** from `.env.compose`, for example
`MP_PRICEPAL_MODEL_GROQ_API_KEY`. Templates include all new settings. No frontend
key or frontend rebuild is required.

Deploy the updated image and run its normal Alembic upgrade before starting the
new workers. The migration `p02f20261203` adds a durable turn-coordination table;
it does not alter pricing or order tables. Restart/recreate the API, dispatcher
and dialogue worker with the updated environment. From the integration directory,
after the normal deployment/migration:

```sh
docker compose --env-file .env.integration -f compose.integration.yaml up -d --force-recreate api dispatcher worker-dialogue
```

Changing a file alone does not update existing containers. Do not run `down -v`.
To temporarily prefer Groq while Gemini is unavailable, set
`PRICEPAL_MODEL_PROVIDER=groq` and `PRICEPAL_MODEL_FALLBACK_PROVIDER=gemini`.
Groq always reads the `PRICEPAL_MODEL_GROQ_*` settings, including when primary.
Set fallback to `disabled` to use only the primary; primary `disabled` stops both.
A missing provider key removes that provider from the route. No usable key means
no model calls. A completed or interrupted turn is never rebilled after changing
configuration; test recovery with a **new** message.

## Failure and budget behavior

Each provider is attempted at most once per stage. Interpretation tries the primary
then fallback on provider failure, timeout, rate limit or unusable output. Writing
prefers whichever provider interpreted successfully. If interpretation succeeds but
writing fails, only writing fails over; the buyer's offer is not reinterpreted.
A provider that failed is skipped for the rest of that turn. A healthy turn normally
uses two calls; a failed primary commonly uses three. The bounded worst case is
four attempts, including both writing attempts. There are no hidden transport retries.

Every network attempt has an independent durable budget reservation and usage
record. Daily spend/calls, concurrency and buyer/store/global minute limits remain
shared across providers. A local limit is never bypassed through fallback. Circuit
breakers are separate by provider/model so Gemini failures do not disable Groq.
Defaults remain conservative: 100 requests/day, 10/minute globally, 6/minute/buyer
and 30/minute/store. These count **model requests**, not buyer messages. Free-tier
provider token/minute and daily limits may be reached earlier than these local caps.

Each attempt defaults to eight seconds. Routed turns have a separate 30-second
total call budget, configurable up to 60 seconds. No database connection or business
lock is held during provider I/O. A durable coordinator prevents concurrent delivery,
worker restarts or stale responses from issuing duplicate offers or model calls.
Late results after seller takeover, new activity or catalog changes are discarded.

If both interpretation providers fail, the buyer retains structured offer controls
and seller handoff. If wording alone fails validation, the authorized backend reply
is used. There is no promise that two free services provide uninterrupted service.
For launch reliability, provision enough paid capacity, alerts and an operational
fallback; free allowances are useful for initial testing, not an SLA.

Groq pricing defaults reserve at $0.17/input-million and $0.36/output-million tokens
for GPT-OSS 20B, checked 3 December 2026. Set the corresponding
`PRICEPAL_MODEL_GROQ_INPUT_MICROUSD_PER_MILLION=170000` and
`PRICEPAL_MODEL_GROQ_OUTPUT_MICROUSD_PER_MILLION=360000` when rates change.
Reservations use these conservative rates even on a free account; they are not
provider invoices. Unknown usage keeps its reservation. Reasoning tokens are counted
once, without storing or replaying model reasoning. No automatic paid-plan upgrade
or model substitution occurs.

## Verify and operate

Send a new product question and a fresh reasonable offer through the buyer UI.
Check the worker's safe `dialogue.failure` and `dialogue.failover` records and the
usage report's per-provider totals. Logs contain provider, stage and bounded reason,
with HTTP status where available; they omit keys, prompts and response bodies.
`docs/pricepal/model-operations.md` has deployed report/log commands.

For isolated language-quality evaluation, run the existing synthetic corpus against
one explicitly selected provider:

```sh
PRICEPAL_MODEL_PROVIDER=groq venv/bin/python scripts/evaluate_dialogue.py --live-synthetic --limit 3
```

Use `.venv/bin/python` if that is your local interpreter directory. This evaluation
command deliberately disables fallback for its run: it tests the named provider,
allows no retries and uses its own maximum $0.10 reservation cap. Do not put keys
on the command line. The deployed image excludes `scripts/`; run this from the
repository checkout with your ignored environment, not inside the slim container.

Automated verification uses synthetic HTTP responses and isolated PostgreSQL/Redis:
503/429/timeouts, strict schemas, shared quotas, writing-only failover, replay,
concurrent delivery, encrypted replies, seller takeover and unsafe wording. Those
checks establish implementation behavior, not live Groq language quality. Live
acceptance remains pending until a configured Groq key is exercised on deployment.

## Provider references

- https://console.groq.com/docs/structured-outputs
- https://console.groq.com/docs/model/openai/gpt-oss-20b
- https://console.groq.com/docs/rate-limits
- https://console.groq.com/docs/your-data

Free limits and supported model capabilities can change; verify the account's
console before changing quotas or selecting another model. This adapter's strict
JSON and GPT-OSS reasoning settings must be supported by the configured model.

## Conversation continuity

For a selection containing one unit, a grounded unit price and selection total are
the same; the assistant does not need a basis question. For multiple units, a clear
per-unit price is converted by the backend to an exact whole-kobo selection total.
A genuine basis clarification keeps only its grounded pending amount, scoped to
the immediately preceding server reply and unchanged negotiation/catalog. An
answer such as “it's per unit” resolves that question; it never accepts the deal
or changes the basket. Intervening messages or catalog/authority changes clear it.
Older saved clarification replies lack this metadata: restate the amount once
rather than relying on arbitrary historical chat extraction.

The writer gets an explicit list of immutable amount placeholders. Unsupported
amounts still cause safe wording fallback. Offer notices are appended once by the
backend; existing historical messages are preserved. When investigating unavailable
responses, distinguish invalid output from a provider outage or local quota denial.
The owner’s 3 December logs confirm Groq was used, but its final interpretation was
rejected as invalid; a failover event alone does not prove a successful reply.

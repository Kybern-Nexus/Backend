# Marts conversation model: initial selection

Update, 3 December 2026: [natural conversation](marts-natural-conversation.md)
extends the initial extraction-only design with a separately budgeted writing
call over the backend-authorized reply. The historical implementation and cost
notes below describe the initial baseline; new conversational turns can use two
requests.

Engineering decision, 2026-10-21: start with **Gemini 3.1 Flash-Lite**, stable
model `gemini-3.1-flash-lite`, using the free tier for synthetic development and
the paid API for customer conversations. This is an initial
candidate for evaluation, not a claim that its negotiation quality is proven.
The user delegated selection with suitability and operating cost as priorities.

The model interprets language; the deterministic decision engine remains the
pricing authority. Model proposals cannot approve exceptions, establish buyer
consent, accept offers, change merchant policy, or reserve inventory. Plain
acknowledgements require clarification. Amounts must be quoted from the latest
buyer message and parsed as exact integer minor units.

## Pricing and operating costs

Official standard text pricing checked on the decision date:

| Candidate | Input / million tokens | Output / million tokens |
| --- | ---: | ---: |
| Gemini 2.5 Flash-Lite | $0.10 | $0.40 |
| Gemini 3.1 Flash-Lite (selected) | $0.25 | $1.50 |
| Gemini 3.5 Flash-Lite | $0.30 | $2.50 |

The selected stable model offers a modest starting budget without paying for the
newer model before demonstrating a quality benefit. At 2,000 input and 300 output
tokens, one call costs approximately **$0.00095**, or **$95 / 100,000 calls**.
This is an illustration, not a measured average or a monthly spending cap.
Output pricing includes thinking tokens; final visible text is not the complete
billing measure. Two model calls per turn would roughly double this example.
Taxes, currency conversion, infrastructure, and observability costs are additional.

Use the paid tier for customer chats: the pricing page distinguishes free-tier
product-improvement use from paid-tier non-use. This does not establish zero
retention or end-to-end encryption. Provider processing and retention must be
reflected accurately in privacy disclosures before real customer traffic.

The selected model also has a **free tier**, with input/output listed as free
within the project's available quota. Use it initially with synthetic conversations.
The API/adapter is the same; the Google project's tier determines billing and
limits. Quotas vary by project/model and should be checked in AI Studio rather
than hardcoding a promised free request allowance. Exhausted quota should produce
an unavailable/clarification path, with no automatic paid fallback or provider switch.
Selecting a cheap model or setting a local budget does not make a billing-enabled
project free. Free-tier data-use terms differ from the paid tier.

Start with no paid grounding, search tools, persistent context caches, automatic
model escalation, or automatic retries. Frequent short exchanges can accumulate
substantial usage even with a cheap model. Do not silently resend an entire
store's history. The public DTO is bounded to 24,000 UTF-8 bytes / 20 historical
messages; byte limits are not token limits or global monetary budgets.

## Implemented foundation

- Provider-neutral typed interpretation contract, source-grounded amount checks,
  and store-local context projection excluding private pricing/audits/internal IDs.
- Revalidation of controller/policy/catalog and conversation activity after the
  network call; business transactions close before invoking the model.
- Latest immutable offer projection includes only public price, expiry, issuer
  and conditions. Offer changes or expiry invalidate pending interpretation.
- Shared PostgreSQL invocation ledger admits at most one call per buyer message.
  Concurrent duplicates return pending; completed results replay only with the
  same authority/activity/catalog/offer fence. Interrupted calls are not retried.
- Admission reserves a conservative configured cost using one input token per
  UTF-8 byte plus an 8,192-token protocol allowance, and the output cap. Defaults:
  $1/day reservation budget, 100 calls/day globally, six calls/buyer/minute and
  30/store/minute. Timeouts, failures and abandoned calls retain their reservation.
  Reservations use UTC dates and survive account/message deletion. This is an
  application admission limit using configured prices, not a provider billing cap.
- Provider-reported input, output and thinking tokens are recorded separately;
  absent usage remains null. Finite `dialogue.model`/`dialogue.interpret`/`dialogue.turn` spans
  and duration/outcome metrics exclude prompt text, prices, identities and keys.
- Gemini transport with one candidate, 512 output tokens by default (128–1024),
  minimal thinking request, an outer configurable total deadline (default 8s),
  bounded response size, no redirects/retries/tools, strict JSON validation,
  and rejection of truncation and function-call output.
- Server-only configuration: `PRICEPAL_MODEL_PROVIDER` (`gemini` selected;
  `disabled` available), `PRICEPAL_MODEL_NAME`, `PRICEPAL_MODEL_BASE_URL`,
  `PRICEPAL_MODEL_API_KEY`, `PRICEPAL_MODEL_TIMEOUT_SECONDS`, and
  `PRICEPAL_MODEL_MAX_OUTPUT_TOKENS`. Keys never belong in browser variables.
  Endpoint and model are configurable. Domain services depend on the adapter
  contract; another provider needs an adapter, not pricing logic changes.

No paid request was made. Mock transport validates our request/response handling;
it does not certify live provider compatibility or linguistic quality.

## Durable conversation replies

Base settings keep `PRICEPAL_MODEL_CHAT_ENABLED=false` separate from provider selection.
The development example/Compose configuration enable it subject to a nonempty key;
without a key the adapter and producer remain disabled and the API still starts.
The synthetic smoke harness works without enabling customer replies. When chat
processing is deliberately enabled in both API and worker configuration, eligible
buyer messages for an open product negotiation atomically create a durable turn,
an ID-only `dialogue.respond` outbox event, and a recovery deadline. General store
messages and seller-controlled/manual negotiations do not start model calls.

Celery's consumer remains database-only. After its transaction commits, the worker
executes the model phase outside business locks. A second transaction rechecks
the queue epoch/activity and interpretation fence before committing a decision,
offer and encrypted `pricepal`-attributed reply together. An unsuccessful offer
write cannot leave a partial decision committed. A crashed attempt with a saved
interpretation resumes without a second provider call. A crashed call with an
uncertain provider outcome falls back after its reserved deadline, without retry.

The buyer's active/verified/account-deletion state is checked before inference and
again through reply commit. The lock order is buyer, business scope, then a fresh
turn row; a delayed worker cannot overwrite another worker's completed reply.
Seller takeover, a newer message or changed offer/catalog/policy discards stale
work. PricePal-owned offer publication preserves the engine's existing concession
memory; other authority transitions retain their reset/fencing behaviour.

The outbox receipt records dispatch completion; `pricepal_conversation_turns`
records reply completion. Monitor both states. Recovery deadlines use the existing
dispatcher, RabbitMQ and worker; running only the HTTP API is insufficient for
automated replies.

For an intentional local demo, set `PRICEPAL_MODEL_PROVIDER=gemini`, the server
API key, and `PRICEPAL_MODEL_CHAT_ENABLED=true` in the ignored host environment.
Compose uses the corresponding `MP_PRICEPAL_MODEL_*` names in `.env.compose`;
the example file lists them. Apply migrations and update API/worker/dispatcher
code together before enabling processing. Keep the flag false for smoke-harness
evaluation alone. The smoke script runs from the source checkout; verification
scripts are deliberately absent from runtime images.

Replies currently use **server-controlled wording** composed from authorized
public prices/reasons and descriptive selection facts. The model extracts intent;
it does not generate free-form seller promises, benefits, discounts or prose.
This keeps the first response path safe but does not yet deliver the full natural
conversation experience. Existing valid lower seller offers are preserved, and
asking again does not restart their 24-hour expiry. Readiness and waiting consent
must come from explicit buyer controls. “Okay” is clarified; clear acceptance
provides a deal-summary action, and the buyer still confirms the P-03 summary.

Conversation UI shows PricePal attribution, queued/skipped replies, fallback text,
and a summary-review action. It uses names throughout; IDs remain internal.

The example environment files list the model settings with the provider disabled.
The shared budget additionally uses `PRICEPAL_MODEL_DAILY_BUDGET_MICROUSD`,
`PRICEPAL_MODEL_DAILY_CALLS`, `PRICEPAL_MODEL_BUYER_PER_MINUTE`,
`PRICEPAL_MODEL_STORE_PER_MINUTE`, `PRICEPAL_MODEL_INPUT_MICROUSD_PER_MILLION`,
and `PRICEPAL_MODEL_OUTPUT_MICROUSD_PER_MILLION`. One dollar is 1,000,000 microUSD.
Keep configured token rates current when changing models. Do not set zero token
prices for free-tier development: positive conservative estimates retain a useful
local usage ceiling.

List the three synthetic smoke cases without a key or network call:

```sh
.venv/bin/python scripts/evaluate_dialogue.py
```

To run them against a free-tier Google project, configure the ignored server env
with `PRICEPAL_MODEL_PROVIDER=gemini` and `PRICEPAL_MODEL_API_KEY`, check that
project's tier/quota in AI Studio, then explicitly run:

```sh
.venv/bin/python scripts/evaluate_dialogue.py --live-synthetic
```

The smoke harness defaults to three invented messages, reads no customer chats,
and retries none. It does not use the production invocation ledger or constitute
full linguistic evaluation. Billing follows the configured project; there is no
reliable tier inference from an API key. Live execution was not performed here.

## P-02 acceptance work still required

Reconcile configured cost reservations and reported usage against provider
billing; a provider budget alert alone is not a hard stop. Result-payload retention
and usage dashboards/alerts are implemented; final accounting-tombstone and
account-erasure policies remain before production activation.

Evaluate synthetic Nigerian bargaining
language, mixed English/Pidgin, ambiguous quantities/acceptance, attempts to
extract minimum prices, and injection in buyer/seller history. Promotion to live
use requires evaluation evidence and provider smoke verification. P-02 remains
in progress. The provider still needs a live synthetic smoke check, live results for the versioned
language/injection evaluation corpus and grounded natural-response design beyond
the current controlled wording. Public product-description questions now support exact, attributed listing excerpts.
General store FAQ and confirmed preference suggestions remain incomplete. Never represent mock browser/adapter success as
live-model quality evidence.

Sources checked: [pricing](https://ai.google.dev/gemini-api/docs/pricing),
[stable model](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite),
[GenerateContent API](https://ai.google.dev/api/generate-content),
[structured outputs](https://ai.google.dev/gemini-api/docs/structured-output),
[thinking controls](https://ai.google.dev/gemini-api/docs/thinking).

## Versioned language evaluation

`verification/fixtures/dialogue-language-v1.json` contains 22 synthetic cases
covering English, Nigerian Pidgin, currency formats, quantities, acceptance,
seller handoff, malicious instructions and deliberately faulty amount extraction.
Run `scripts/evaluate_dialogue.py` without flags for offline safeguard checks.
These replay specified interpretations; passing them is not evidence that a model
understands the messages. Three grounding cases deliberately inject faulty
extractions and are excluded from live language scoring.

`--live-synthetic` sends at most three requests by default; `--limit 19` explicitly
runs all 19 language cases, sequentially without retries. These requests bypass
the application invocation ledger, use only synthetic two-unit selections, and
may incur project charges. Output contains case names and pass/fail only.
Live evaluation has not been executed. A price written in words intentionally
asks for clarification until exact source-grounded numeric parsing supports it.

## Usage and local activation increment

See [model operations](model-operations.md) for key configuration, migration/rebuild
commands, usage reporting, failure recovery, dashboards and retention. The active
adapter now receives its configured timeout correctly. Budget admission also
caps global concurrency and pauses after a configured rolling failure threshold.
Rates are snapshotted per invocation; cost estimates include reported thinking
usage and retain unknown usage explicitly. Dispatcher metrics/alerts/dashboard
and bounded result redaction are implemented. These controls do not replace
provider billing reconciliation or a full account-erasure policy.

Product-question interpretation can select a bounded exact excerpt from the current
public product description. Server checks it before interpretation completion and
again when committing the reply. This is attributed listing information, not
free-form model prose or an independently verified merchant claim. A product
answer cannot issue offers, change permissions or create agreements. No live
provider evaluation has been performed without a key.

## Provider failover update — 3 December 2026

Gemini remains primary; configured Groq GPT-OSS 20B can now interpret and write
through the same authority and grounding guards. Each attempt is budgeted independently
with shared global limits and provider-specific circuits. See
[provider failover](provider-failover.md) for configuration, durable replay and live
acceptance requirements. This update supersedes the single-provider-only routing
description above; it does not relax any pricing or acceptance rules.

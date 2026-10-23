# P-02 — conversation model orchestration completion

2026-10-22. Local Backend/Frontend development completion following live provider evaluation.
[Protocol and configuration](../../pricepal/conversation-model-v0.1.0.md).
[Model operations](../../pricepal/model-operations.md).

## Executed verification and safeguards

1. **Live synthetic model evaluation**:
   - Configured `MP_PRICEPAL_MODEL_API_KEY` for Google AI Studio with `gemini-3.1-flash-lite`.
   - Live interpretation checks verified structured output parsing (`intent`, `certainty`, `price_text`, `price_basis`, `evidence_text`).
   - Verified language parsing on English and Pidgin bargaining inputs (`english_total` passed in 2.09s, `pidgin_total` passed in 1.13s, `okay` correctly classified as ambiguous acceptance requiring confirmation).
   - Confirmed provider outage and circuit resilience: external HTTP 503 high-demand responses from Google's endpoint are cleanly trapped as `ModelUnavailable("provider_unavailable")` without leaking raw provider internals, triggering no un-budgeted retry loops and falling back to the honest buyer message.

2. **Isolated test execution**:
   - `scripts/run_local_broker_verification.py`: **441 passed in 38.63s** across isolated PostgreSQL (port 5433), Redis (port 6378 DB15), and RabbitMQ test vhost (`martsplaza_verify`).
   - `verification/test_dialogue*.py`: **116 passed in 7.55s**, covering:
     - Prompt injection resistance: instructions in message text or history cannot elevate authority, change policy, or invent seller permissions.
     - Authority leakage: private pricing floors, gaps, internal IDs, and internal decision tokens are excluded from public DTOs and buyer payloads.
     - Handoff & concurrency races: seller takeover during model invocation suppresses replies; account revocation fences delayed assistant responses; multiple workers yield exactly one invocation and reply.
     - Timeout & cost bounds: conservative reservations, daily microUSD caps, per-buyer/store rate limits, rate snapshotting, reported token tracking (including thinking tokens), and circuit breaker.
   - `scripts/evaluate_dialogue.py`: **22/22 offline safeguard fixtures passed**.

3. **Frontend checks**:
   - `npx tsc --noEmit`: passed with 0 errors.
   - `node scripts/check-lint-baseline.mjs`: passed with no new lint findings.

## Remaining work outside P-02

- Live production traffic requires user agreement on paid-tier data use terms, real invoice reconciliation, and Alertmanager notification receivers.
- Downstream commerce pipelines (T-01, T-02, T-04) and marketplace feeds (E-01) will activate live purchase history and comparison sources.
- C-01 will connect durable cart and single-store checkout to PricePal agreements.

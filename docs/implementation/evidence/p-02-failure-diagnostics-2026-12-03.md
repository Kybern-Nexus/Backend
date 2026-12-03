# P-02 unavailable-reply diagnostics — 3 December 2026

The owner reported an unavailable reply to a clear ₦67,800 total offer. The local
amount parser accepts that message. The owner's EC2 report showed six admitted
calls, 6% of the daily call allowance, 1.8722% of the reserved daily budget, no
active/expired invocations or queued turns, and no open circuit. Four calls were
interpreted and two unavailable. Retrying after a 60-second pause still failed.

These observations exclude exhausted daily caps at the snapshot, but do not
identify the historic failure. Two unavailable invocation rows can include writing
failures, whereas an admission denial creates no billed invocation. No claim that
Gemini throttling, timeout or a local minute limit caused this incident is made.

The repair preserves allowlisted failure reasons for new failed invocation results,
adds safe `dialogue.failure` logs with stage/reason, and reports aggregate failure
counts, current configured limits and recent global call count. It distinguishes
local buyer/store/global/daily admission from provider HTTP 429, authentication,
model access, rejected requests, network/timeout, truncation and invalid output.
Old failures remain `unknown`; no historical reason is invented. Configuration and
expired-reservation fallbacks also have finite diagnostic events. Buyer fallback
wording no longer asserts that every failure is a connection problem.

No raw provider body, exception text, key, prompt, buyer identity or private price
is exported. Existing SafeJSON/OTLP boundaries reject forged arbitrary fields.
Limits, provider requests, automatic retry policy, pricing and authority rules
are unchanged. Existing internal JSON results need no database migration.

Validation: **119 passed in 30.99s** on isolated backend_verify PostgreSQL/Redis,
using synthetic adapters and HTTP MockTransport, with actual provider requests
blocked. Tests cover classification, safe logs, persisted/aggregate failure
reasons, unknown historical/untrusted values, local denial without a provider
request, writing/interpretation replay and authority races, usage and telemetry.
Configured Ruff security, selected imports, tracker/release coverage and whitespace
checks passed. No live Gemini key is configured in this cloud workspace.

After deployment, reproduce with one fresh message and inspect the dialogue worker
log command in `docs/pricepal/model-operations.md`. The root cause remains open
until a fresh failure reason or equivalent deployed evidence is obtained.

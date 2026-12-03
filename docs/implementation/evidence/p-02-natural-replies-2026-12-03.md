# P-02 natural-reply regression repair — 3 December 2026

Owner review correctly identified that Gemini extracted intent while all displayed
responses were fixed server templates. Above-list bids could also trigger a
lower counteroffer without pointing out the buyer's likely amount/quantity error.

The configured Gemini adapter now adds a separately admitted writing call after
a rollback-only preview of the backend decision. The writer sees public context
and the authorized reply, with immutable amount placeholders. Final commit
rechecks original authority and the authorized reply fingerprint. Generated
wording is encrypted before entering the invocation ledger; stock, prices,
acceptance and handoff remain controlled by backend services. Existing fallback
responses remain available for provider, budget or output-validation failures.

Above-list chat offers now ask for clarification with listed/bid totals, without
recording a decision or issuing an offer. Structured offer controls reject the
same overbid with 422. Existing lower commitments and historical command replays
are preserved. No migration, dependency, port or frontend change is required.

## Executed evidence

The command recorded in E-P02-005 passed **207 tests in 25.92 seconds** on isolated
`backend_verify` PostgreSQL/Redis, using synthetic adapters and HTTP MockTransport.
Coverage includes:

- Configured Gemini extraction and writing schemas, displayed model wording and
  separate usage records.
- No database connection held during writing; preview leaves no offer/decision
  or epoch/concession change before the final reply commits.
- The ₦10,000 bid against a ₦7,500 listed selection, with no lower offer created.
- Changed/invented/repeated/reordered amounts, raw currency, Unicode digits,
  unsafe transaction claims, links, private-minimum language and overbid omission.
- Natural greeting, listing-backed answers and exact excerpt retention.
- Seller takeover, buyer message and catalog changes during writing discard the
  response; existing inference/commit races remain covered.
- Provider failure and unsafe-writing fallback, encrypted result storage,
  duplicate-event replay without rebilling, independent budget admission and
  continuation with a single concurrency slot.
- Existing deterministic engine/service, context, amount extraction, usage,
  language corpus and telemetry regressions.

The separate offline evaluator passed **22/22** safeguard fixtures. Backend Ruff
security, selected new-module imports/security checks, tracker/release coverage
and `git diff --check` were checked as part of closeout.

Source hashes are recorded in the companion manifest. Generated state-disclosure
footers remain backend text. Free prose screening is defense in depth and cannot
prove every possible semantic claim; live language acceptance must assess
unsupported claims, relevance and naturalness as well as price correctness.

## Practical limits and remaining acceptance

There is no configured model key in this cloud workspace. **No live Gemini call,
new browser deployment or owner acceptance of generated prose is claimed.** The
historical P-02 baseline remains recorded separately from this revision's language
quality acceptance under R-01. Redeploy API/worker with existing server-side model
settings, then use fresh messages and the scenarios in
`docs/pricepal/marts-natural-conversation.md`.

Two-stage turns can consume two separately rate/budget-limited calls. Configured
caps have not been silently raised. Both stages retain reservations after errors;
the second stage can fall back without losing a valid backend offer. Usage
reports count actual admitted requests rather than equating each turn to one call.

Payluk multi-item work is paused by the owner's conversation review. Its contracts
remain available; multi-item buyer checkout has not been enabled by this repair.

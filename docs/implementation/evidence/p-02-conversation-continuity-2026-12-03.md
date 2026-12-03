# P-02 conversation continuity repair — 3 December 2026

The owner supplied a one-item perfume negotiation: an offer notice appeared twice,
a bare ₦85,000 offer triggered a unit/total question, answering that question
triggered it again, and a later reply was unavailable. EC2 logs establish Gemini
HTTP 503/timeouts, successful fallback routing to Groq, one writing rejection for
changed amount placeholders, and a final Groq interpretation `invalid_output`.
They do not establish a rate-limit failure. Raw model bodies were not requested.

Repairs:

- The backend owns the offer notice once. The authorized writing prompt omits it;
  exact repeated echoes are removed before the backend appends it once. Historic
  persisted messages are not rewritten.
- A grounded price for one selected unit does not require unit-versus-total
  clarification. Explicit unit prices for larger selections are multiplied by
  the selected quantity, with exact whole-kobo and maximum-money checks.
- A genuine basis question retains its grounded pending amount. Only the immediately
  preceding server clarification in the same negotiation/epoch and unchanged
  catalog can supply it. A clear model interpretation of the next answer can
  resolve that amount without copying arbitrary historical prices. Seller messages,
  unrelated replies and catalog changes clear it. This never accepts a deal or
  changes selected quantity.
- The interpretation prompt/schema explicitly support per-unit follow-ups with no
  new amount. The writer receives the exact required placeholder list and is told
  to acknowledge revised bids even when the authorized counter stays the same.
  Incorrect amounts or unsupported transaction claims remain rejected.
- A failover event is emitted only when another eligible provider exists. It no
  longer names Gemini as a writing fallback after Gemini already failed that turn.

No private minimum or automatic price concession is introduced. A merchant's rules
can legitimately keep the current counter; better wording must not invent a lower
price or claim a sale. No quota increase, model retry or key change is included.
There is no schema migration: the added DTO fields and server action metadata are
backward compatible. Older clarification records without pending metadata require
a fresh explicit offer; arbitrary chat history is never mined to backfill amounts.

Validation: **275 passed in 30.44s** across all dialogue, expression, settings and
safe telemetry regressions on isolated backend_verify PostgreSQL/Redis with mocked
provider HTTP. The real queue/reply tests include multi-unit basis resolution,
seller/catalog invalidation and duplicate notice echoes. The extended synthetic
language corpus also passed (27 cases/checks), adding the owner's bare amount,
80k shorthand and pending per-unit answer. Static security, imports, whitespace,
tracker and release coverage checks passed. No live provider output or customer
data was used. A test initially attempted to mutate an immutable selection; it was
corrected to create the second selection through the normal service instead.

Commands:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_dialogue*.py verification/test_marts_expression.py verification/test_settings.py verification/test_diagnostics.py verification/test_telemetry.py --tb=short
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_dialogue_corpus.py --tb=short
.venv/bin/ruff check --config ruff-security.toml api main.py
```

Next: deploy, then repeat a new one-unit offer and a separate multi-unit basis
clarification against the live model. The EC2 logs confirm Groq is configured and
used; the latest language changes remain pending deployed acceptance under R-01.
The owner's previous conversation is evidence of a gap, not a completed quality gate.

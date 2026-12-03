# P-02 revised-budget output handling — 3 December 2026

The owner supplied a body-lotion negotiation: ₦6,000 received a counter, then
“No, I really cannot go above 5,000” and “what do you mean?” both received
unavailable replies. Deployment c3aa8ff completed successfully. The owner's EC2
logs at 16:38:16 and 16:38:49 UTC show Groq interpretation invalid_output after
Gemini HTTP 503/timeouts. No rate-limit rejection is shown. Those historic logs
cannot identify which parse/usage check rejected the responses.

A concrete schema/validator mismatch was reproduced independently: the provider
JSON schema permits correctly typed evidence_text/price_text on all intents, while
the internal interpretation prohibits irrelevant extraction. The transport now
validates a typed Extraction first, drops only fields irrelevant to that intent,
then constructs the unchanged strict internal Interpretation. Schema-valid unused
text cannot take an otherwise valid turn offline. Malformed types, extra fields,
unknown intents, duplicate keys and oversized output remain rejected. Applicable
prices still require exact current buyer-message grounding, and product answers
still require exact current listing evidence. Existing direct contract-rejection
security tests remain unchanged and pass.

The interpretation instructions explicitly treat a reduced maximum budget as an
offer. A separate explanation_question intent produces a server-authorized current
offer explanation, without a new decision, offer or agreement. This lets the writer
explain the current state rather than repeat a generic invitation to ask a question.
No forced price concession, sale acceptance, retry or quota increase is introduced.

Safe invalid_output diagnostics now include an allowlisted output_issue: JSON,
shape, bounds, duplicate key, known schema field, contract, provider envelope or
usage metadata. They exclude raw output, keys, error messages/values and arbitrary
field names. This provides evidence for any remaining deployed rejection rather
than assuming all invalid outputs have this same cause. Groq's per-call usage
handling remains strict; this repair does not invent missing usage.

Validation: **292 passed in 33.92s** across dialogue/expression/settings/diagnostic
and telemetry tests on isolated backend_verify PostgreSQL/Redis with synthetic
HTTP and accounts. The reported transcript test was then strengthened with a
₦9,000 listing so both buyer offers are below the listing; that focused test also
passed. Tests cover irrelevant-field projection, malformed/authority-field
rejection, safe output diagnostics, revised-budget continuity and explanation
without issuing another offer or accepting a deal. Ruff security/import checks,
tracker/release-map validation and whitespace checks pass. No live Groq key is
present in this cloud workspace, so no live provider output was reproduced here.

Commands:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_dialogue*.py verification/test_marts_expression.py verification/test_settings.py verification/test_diagnostics.py verification/test_telemetry.py --tb=short
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_dialogue_continuity.py::test_reported_revised_budget_and_explanation_do_not_create_unavailable_reply --tb=short
.venv/bin/ruff check --config ruff-security.toml api main.py
```

No migration or frontend change is required. Deploy and repeat a fresh revised
budget and explanation. Live language acceptance remains open under R-01; the
historic failures are not retrospectively declared fixed by a synthetic test.
While Gemini keeps returning 503, explicit primary=groq/fallback=gemini server
configuration avoids paying its timeout latency before every fallback.

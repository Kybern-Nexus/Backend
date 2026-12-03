# P-02 independent Groq failover — 3 December 2026

Gemini's deployed structured generation probe returned HTTP 503. This change adds
Groq GPT-OSS 20B as a server-configured fallback for interpretation and writing,
without moving price or transaction authority into either model. The owner has
created a Groq key; live deployment/key configuration and language acceptance are
still pending. No key was requested in chat, committed or used in these tests.

Each external attempt is reserved and recorded independently in the existing
invocation ledger. Global and buyer/store limits stay shared. Provider circuits are
independent. The successful interpreter's provider writes first; writing-only
failure does not repeat interpretation. Unusable prose falls back to the authorized
backend reply. Both providers failing leaves offer controls and seller handoff.

A separate durable coordinator fences routed turns, preserves encrypted wording
for replay and prevents concurrent workers/restarts/configuration changes from
rebilling an interrupted turn. Provider I/O holds no database connection. Completed
coordinators can have results redacted under the existing retention policy without
losing dedupe tombstones. Migration `p02f20261203` has a populated-record downgrade
guard. Existing single-provider invocations remain replayable after enabling routing.

Validation: **266 passed in 30.43s**.

Verification uses isolated backend_verify PostgreSQL/Redis, synthetic HTTP transports
and synthetic accounts only; real external requests are blocked. The combined
transport test starts with the configured Gemini adapter returning 503, then uses
the real Groq request/response adapter for interpretation and writing, takes the
normal queue/worker path and commits exactly one authorized offer. It does not
claim a live Groq or provider-wide availability result.

The regression selection covers Groq's strict schema, key isolation, hidden reasoning
handling, safe errors, cost reservation/usage, circuit isolation, local admission,
writing-only failover, duplicate workers, total timeout, seller takeover, unsafe
wording, configuration switches, retention and migration downgrade protection.
It also retains existing extraction, overbid, authority, expression and telemetry
checks. The targeted end-to-end test initially skipped normal queue intake; its
setup was corrected to consume the outbox event before calling the worker.

Commands:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_dialogue*.py verification/test_marts_expression.py verification/test_settings.py verification/test_diagnostics.py verification/test_telemetry.py --tb=short
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/verify_dialogue_migration.py
.venv/bin/ruff check --config ruff-security.toml api main.py
.venv/bin/python scripts/update_implementation_tracker.py --check
.venv/bin/python scripts/check_release_coverage.py --check
git diff --check
```

Migration rehearsal passed: empty disposable database → head → pre-P-02 baseline →
head, including creation/removal/recreation of `marts_model_route_runs`. The
populated-record downgrade guard is exercised separately by the regression suite.
No deployed database was modified. Ruff security, tracker/release coverage, Compose configuration (synthetic required values) and whitespace checks passed.

Deployment instructions and current limits are in
[provider failover](../../pricepal/provider-failover.md). Free limits are an account
allowance, not an uptime guarantee. Key configuration, live Groq language evaluation
and deployed buyer-flow acceptance remain the next steps under R-01; this evidence
does not clear the launch gate or resume the paused multi-item checkout work.

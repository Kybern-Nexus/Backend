# F-02 — validated settings and provider boundaries

Recorded 2026-10-20. Owner: Codex (engineering implementer).
Backend base commit: `7fb42bcdf4615d28ef47a76742b0f3f3c21ae0e1`.
Working-tree source hashes: `f-02-source-snapshot.json`. No commit/push performed.
Environment: managed cloud, Python 3.14.8, existing isolated `backend_verify`
PostgreSQL and local Redis. No external provider action performed.

## Acceptance evidence

1. Typed server settings, explicit browser allowlist and capability-oriented ports
   are implemented under `api/infrastructure/`. Compatibility imports and existing
   clients consume those settings. Provider support is declared/checked, not assumed.
2. Negative checks cover missing signing key, malformed secret URL, invalid bounds,
   unsafe origins and production plaintext services/integrations. Signing keys no
   longer default randomly. Secret representations/JSON and sanitized startup
   failures are tested. Database credentials with reserved URL characters survive
   correct escaping. No real secrets appear in evidence.
3. Current database, Redis, browser origins, payment, SMTP and storage configuration
   is centralized. Broker/search queues/indexes are validated reserved settings;
   their runtime adapters remain future tasks. TLS verifies certificates/hostnames,
   timeouts are bounded and S3 retries configured. Financial initialization is not
   blindly retried. See configuration reference for exact scope and limitations.

## Executed verification

- `.venv/bin/python -m pytest verification/test_settings.py -q --tb=short`:
  21 passed (including parametrized negative cases).
- `DB_NAME=backend_verify .venv/bin/python -m pytest verification -q --tb=short`:
  **34 passed**, no skips. Includes existing ownership/isolation, rollback,
  payment idempotency/mismatch and password checks plus new settings checks.
  Network access was allowed for local PostgreSQL/Redis. Payment APIs are mocked.
- `DB_NAME=backend_verify .venv/bin/python -m alembic upgrade head`: passed against
  existing isolated database; no new migration and no fresh-database claim.
- `.venv/bin/python -m ruff check api/infrastructure verification/test_settings.py --select F401,F821`:
  passed.
- `git diff --check`: passed.
- Python import of `api.v1.utils.config.settings` and `main.app`, followed by
  `assert app.openapi()['paths']`: passed without printing settings.
- `.venv/bin/python scripts/update_implementation_tracker.py --check`: passed after
  attaching this evidence and regenerating the dashboard.

## Limits / next

This does not implement server-backed browser sessions, queues/outbox, Elasticsearch
queries, durable notifications, modern payment transport or financial custody.
No frontend modification, provider connectivity/certificate handshake, live email,
image upload, Google login or production deployment was tested. Production TLS
configuration is unit-validated, not evidence of a managed provider connection.
Provider capability declarations must be backed by partner validation in DEC-01.
Legacy wrapper contracts remain until domain slices migrate them.

F-06 (test/security foundation) is the next ready prerequisite before F-03 Compose.

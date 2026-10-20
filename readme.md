# MartsPlaza backend

FastAPI marketplace API for buyers, merchants, stores, products, negotiation,
orders, payments, and administration. The development baseline uses Python 3.14.8,
local PostgreSQL 16, and Redis 7. External integrations are configured separately.

The [MartsPlaza product specification v0.5.0](docs/product/specification-v0.5.0.md)
captures launch requirements, cross-product relationships, future scope, and open
dependencies. PricePal's detailed behaviour and proposed implementation contract are in
[the version 0.1.0 specification](docs/pricepal/specification-v0.1.0.md).
The [architecture design v0.5.0](docs/architecture/design-v0.5.0.md) proposes module
boundaries, data ownership, transaction flows, and implementation review gates.
The [observability contract](docs/observability/contract-v0.1.0.md) defines workflow
telemetry, audit/privacy boundaries, dashboards, alerts, and proposed SLOs.

The [implementation plan](docs/implementation/plan-v0.3.0.md) defines the first
foundation batch and dependency order. The [readiness contract](docs/readiness/contract-v0.2.0.md)
defines tests, security, invariants, and launch evidence. Use the [document index](docs/README.md)
for current versions and precedence.

## Cloud / local development

Run these commands from the repository root. Docker must be running.

```sh
uv python install 3.14.8
uv venv --python 3.14.8 .venv
uv pip sync --python .venv/bin/python --require-hashes requirements-dev.txt
test -e .env || cp .env.development.example .env
# Generate a signing key only when the copied example still has an empty value:
.venv/bin/python -c 'from pathlib import Path; import re, secrets; p = Path(".env"); p.write_text(re.sub(r"^SECRET_KEY=$", "SECRET_KEY=" + secrets.token_hex(32), p.read_text(), count=1, flags=re.M))'
.venv/bin/python scripts/init_compose.py
docker compose --env-file .env.compose -f compose.dev.yaml up -d --wait
.venv/bin/alembic upgrade head
.venv/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

Only copy the example when creating a new `.env`; preserve existing settings.
If the uv cache or runtime installation directory is read-only in a cloud workspace,
prefix uv commands with `UV_CACHE_DIR=/tmp/backend-uv-cache` and, for Python
installation/discovery, `UV_PYTHON_INSTALL_DIR=/workspace/.python`. The system Python
may differ; use this repository's `.venv` interpreter.

Runtime dependencies are declared in `requirements.in` and hash-locked in
`requirements.txt`. Development dependencies are separately declared/locked in
`requirements-dev.in` / `requirements-dev.txt`; Docker installs the runtime lock
only. See [the dependency upgrade record](docs/maintenance/dependencies-2026-10-19.md)
for supported targets, regeneration commands, and validation limits.

- API: http://localhost:8000/
- Interactive documentation: http://localhost:8000/docs
- OpenAPI schema: http://localhost:8000/openapi.json
- PostgreSQL: localhost:5432, database/user `backend`, local password `backend_local`
- Redis: localhost:6379, no password; used by carts and rate limiting

Both services bind to loopback and persist data in Docker volumes. These database
credentials are for isolated development only. `.env` is ignored by Git.

## Service management

```sh
docker compose --env-file .env.compose -f compose.dev.yaml ps
docker compose --env-file .env.compose -f compose.dev.yaml exec redis redis-cli ping
.venv/bin/alembic current
.venv/bin/alembic upgrade head
docker compose --env-file .env.compose -f compose.dev.yaml stop
# Start services again without deleting data:
docker compose --env-file .env.compose -f compose.dev.yaml up -d --wait
```

The API requires Redis at startup; a connection failure stops startup instead of
silently leaving rate-limited endpoints broken. `REDIS_URL` is used by both carts
and rate limiting. For existing cloud setups without `REDIS_URL`, configure
`REDIS_CLOUD_HOST`, `REDIS_CLOUD_PASSWORD`, and `REDIS_PORT` (default 6379).

## External integrations

The API and SQLAlchemy-backed catalog can start without external credentials.
All persistent application records use SQLAlchemy and the configured PostgreSQL
database, including orders, negotiation bids, notifications, transactions, wallets,
and guest sessions. No database HTTP service is required. Redis remains a local
cache for carts and rate limiting. File storage uses the existing R2 integration.

Anonymous carts use a local guest session. Bootstrap `GET /api/v1/auth/csrf`, then call `POST /api/v1/auth/create` with
the CSRF header and exact browser Origin, and
retain the returned HTTP-only `anonymous_session` cookie; subsequent cart calls
validate that session against PostgreSQL. Authenticated carts use server-validated HTTP-only access cookies.
Guest sessions expire after 30 days; tokens are stored as SHA-256 hashes.

Order list/create responses retain a `data` list; order details retain a `data`
object. Settlement uses the existing `successful` payment and `delivered` order
statuses. Payment verification checks the provider reference, amount, currency,
and order metadata before recording payment. Repeated verification does not
create duplicate transactions; repeated settlement cannot credit the seller twice.
Order creation currently supports one seller per order.

Other features require their actual development credentials:

- Paystack: `PAYSTACK_SECRET_KEY`.
- Google OAuth: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`.
- Email: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`.
- Cloudflare R2: `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`,
  `R2_BUCKET_NAME_PRODUCT`, `R2_BUCKET_NAME_LOGO`, `R2_BUCKET_NAME_PROFILE`, and
  optional `R2_PUBLIC_URL_PRODUCT`, `R2_PUBLIC_URL_LOGO`, `R2_PUBLIC_URL_PROFILE`.

This setup verifies API startup and migrations. It does not establish end-to-end
live payment, email, or upload functionality. Most legacy tests remain unchanged
pending the architecture and product review. Targeted PostgreSQL verification
covers the database replacement (see below).

## Focused database verification

These checks use real PostgreSQL transactions and local Redis. Only payment and
email provider calls are replaced. Each check rolls its database changes back.
Use the separate verification database so development data stays untouched:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml exec postgres createdb -U backend backend_verify
DB_NAME=backend_verify .venv/bin/alembic upgrade head
.venv/bin/python scripts/run_verification.py --integration
```

Create the verification database only once. Checks cover order ownership and
lifecycle, negotiations and rollback, notifications, guest session/cart isolation
and expiration, authenticated carts, checkout metadata, payment verification,
settlement idempotency, and rollback after a failed wallet credit.

Browser identity implementation follows the [HTTP-only cookie contract](docs/security/browser-auth-v0.3.0.md); D-01 replaces bearer/localStorage authentication with access/refresh cookies.

Track current work in the [implementation dashboard](docs/implementation/status.md),
with scoped tasks, dependencies, decision blockers, acceptance and evidence. Update
`docs/implementation/tracking/work-items.json` and run
`.venv/bin/python scripts/update_implementation_tracker.py --write` after each slice;
use `--check` to reject a stale/invalid tracker.

Full application/search/observability profiles, memory budgets and the cloud VFS
workaround are documented in the [Compose runbook](docs/development/compose.md).

Durable background execution now has an outbox/receipt/deadline foundation; see
the [execution runbook](docs/implementation/durable-execution.md). Legacy callbacks
and domain-specific handlers are migrated in later slices.

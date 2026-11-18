# Configuration and provider boundaries

F-02, 2026-10-20. Server settings live in
`api/infrastructure/settings.py`; old `api.v1.utils.config` imports remain a
compatibility path. Environment variables override `.env`, explicit constructor
arguments override environment, and unknown legacy variables are ignored rather
than exposed as arbitrary settings. `.env` stays ignored. No new provider secret
is needed for the core local API.

Required: `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `SECRET_KEY` (at least 32
characters). There is no randomly generated signing-key fallback. Missing/invalid
configuration stops startup with field names only. `load_settings` sanitizes
validation/encoding failures; callers must not log raw validation exceptions or
manually unwrap and serialize secrets. `SecretStr` masks credential values in
ordinary settings representations/JSON. Connection strings are unwrapped only
at SDK boundaries. Do not log the computed `DATABASE_URL`.

`public_browser_config()` is an explicit allowlist containing frontend URL and
Google's public client ID. It is not exposed as a new route. Never send
`model_dump()` of server settings to clients, even when credentials are masked.

| Area | Variables / behavior |
| --- | --- |
| PostgreSQL | `DB_HOST/PORT/USER/PASSWORD/NAME`, `DB_SSLMODE`, `DB_SSLROOTCERT`, `DB_CONNECT_TIMEOUT`; SQLAlchemy URL construction escapes credentials correctly. Existing migrations use the same settings. |
| Redis | `REDIS_URL` takes precedence over host fields. Otherwise `REDIS_HOST/PORT/USERNAME/PASSWORD/DB/TLS`; legacy `REDIS_CLOUD_HOST/PASSWORD` aliases remain. TLS requires certificate and hostname verification; optional `SERVICE_CA_FILE`. |
| Shared IO | `IO_CONNECT_TIMEOUT_SECONDS`, `IO_TIMEOUT_SECONDS`, `IO_RETRY_ATTEMPTS` bounded and validated. Retry count currently applies to S3 SDK only. No blind retry of payment initialization is added. |
| Browser / OAuth | `CORS_ORIGINS` JSON array of explicit origins; `FRONTEND_URL`, `GOOGLE_CLIENT_ID/SECRET/REDIRECT_URI`. No hardcoded production origin list. Session/cookie/CSRF lifecycle remains D-01. |
| Payment gateway | `PAYSTACK_BASE_URL`, `PAYSTACK_SECRET_KEY`; bounded connect/read timeouts, verified certificates. Missing key gives unavailable response. Existing amount/async transport semantics are legacy; exact-money/custody redesign remains C/T work, not certified by this configuration change. |
| Object storage | `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID/SECRET_ACCESS_KEY`, `STORAGE_REGION`, `R2_BUCKET_NAME_PRODUCT/LOGO/PROFILE`, corresponding `R2_PUBLIC_URL_*`; configured CA, timeouts and bounded SDK retries. Existing compatibility wrapper still named R2Client; other S3-compatible endpoints can be configured. |
| Email | `SMTP_HOST/PORT/USER/PASS/FROM`, `SMTP_SECURITY=tls` for implicit TLS (typically 465), or `starttls` (typically 587); verified certificates and bounded timeout. `SMTP_FROM` is independent of SMTP authentication; local Mailpit supports unauthenticated `SMTP_SECURITY=none` (rejected in production). Compose defaults to Mailpit, UI localhost:8025. Existing best-effort send/error handling is unchanged; durable delivery belongs to worker/notification slices. |
| Future broker/search | `BROKER_URL` accepts AMQP(S), `TASK_QUEUE`, `DEAD_LETTER_QUEUE`; `SEARCH_URL` accepts HTTP(S), `SEARCH_API_KEY`, `SEARCH_INDEX`. These are reserved validated configuration, not implemented workers or search adapters. Blank connections do not enable capabilities. |

Production (`ENVIRONMENT=production`) rejects debug mode, non-verified PostgreSQL
TLS, plaintext Redis/broker/search, HTTP browser origins and HTTP integration URLs.
Use `DB_SSLMODE=verify-full` and the provider's CA via `DB_SSLROOTCERT` where needed.
Custom Redis/provider CA is `SERVICE_CA_FILE`; standard SDK trust applies otherwise.
Development HTTP is allowed for local services. Defaults and bounds are defined by
the typed model; `.env.development.example` documents common overrides. CA files
must actually exist in the deployment filesystem; connection verification checks
certificate content/hostname, not configuration construction.

## Adapter scope

Payluk staging now has separate server-only settings for test credentials,
merchant scope, customer profile binding, encrypted notification storage and
explicit feature flags. Both flags default off; enabled staging integrations
are rejected under `ENVIRONMENT=production`. Compose forwards `MP_PAYLUK_*` values
to API, worker and dispatcher only. No secret or encrypted profile is browser configuration.
See [Payluk setup and owner briefing](../commerce/payluk-owner-briefing.md) and
[staging runbook](../commerce/payluk-staging.md). This does not activate checkout,
settlement, refunds, withdrawals or a provider event consumer.

`api/infrastructure/clients.py` constructs Redis clients outside cart policy.
Existing Paystack, SMTP and S3 utility modules are compatibility adapters now
consuming validated configuration. Their current public methods are preserved.

`contracts.py` defines SDK-independent search, task publication, storage,
notification, payment and funds ports. Its capability check rejects missing
partner custody, per-item holds, idempotency or reconciliation before funds use.
Those declarations need real provider validation; a supplied capability set does
not constitute that validation. No gateway is assigned escrow capabilities.
Future composition must call the capability gate when enabling funds workflows.

Adapters for new services are implemented in their owning slices. Rehosting a
compatible protocol is configuration-only; a different API needs an adapter.
Domain policy must not import provider SDKs for those new integrations. This slice
does not claim all legacy business code is already port-based, or that every
provider is interchangeable.

## F-04 extension

Broker execution is now implemented: shared durable queue/exchange declarations,
configurable classic/quorum type, bounded socket IO/confirm waits, configured retry
limits and receipt visibility. `TASK_QUEUE` defaults to `martsplaza.tasks.v1`.
`WORK_*` and `OUTBOX_*` settings select infrastructure policy; deadlines still take
explicit domain due times. No provider is assigned financial capabilities.
See [durable execution](../implementation/durable-execution.md).

## Diagnostic export

The backend now reads validated `TELEMETRY_ENABLED` and `OTEL_*` settings;
see [diagnostics configuration, privacy and runbook](../implementation/observability.md).
Only OTLP HTTP/protobuf is implemented. Export credentials remain server-only;
no settings dump, browser bundle or committed environment file contains them.
Root trace sampling defaults to 10%; development Compose defaults to 100%.
Diagnostics queues and retries are bounded and intentionally lossy. Business
outbox/audit/deadline records stay in PostgreSQL independently of diagnostic export.

## Browser identity (D-01)

The frontend uses runtime server-only `API_INTERNAL_URL` (Compose
`MP_API_INTERNAL_URL`, default `http://api:8000`), never a browser-visible API host.
`FRONTEND_URL` and `CORS_ORIGINS` must match the exact browser origin. Google
`GOOGLE_REDIRECT_URI` must use that origin's `/api/v1/auth/google/callback`, not a
direct backend callback. Compose passes optional `MP_GOOGLE_*` and `MP_SMTP_*`
values only to the API. Blank providers stay unavailable; tests never contact them.

`ACCESS_TOKEN_EXPIRE_MINUTES=15`, `REFRESH_TOKEN_EXPIRE_DAYS=7` and
`SESSION_ABSOLUTE_DAYS=30` control session lifetimes. Compose exposes them as
`MP_ACCESS_TOKEN_MINUTES`, `MP_REFRESH_TOKEN_DAYS`, `MP_SESSION_ABSOLUTE_DAYS`.
`AUTH_TOKEN_ISSUER`, `AUTH_TOKEN_AUDIENCE`, `AUTH_RATE_IP_PER_MINUTE` (1000) and
`AUTH_MAX_BODY_BYTES` (16384) are validated backend settings; custom deployment
overrides may pass them. Account budgets are five login/registration attempts or
three email requests per minute. The coarse socket-peer budget is shared behind
the BFF; configure trusted edge limits independently. See
[browser-auth v0.3.0](../security/browser-auth-v0.3.0.md).

Payluk `PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED` defaults to false and is
nonproduction-only, exclusive with operational flags. It authenticates signed test
account scope into encrypted review-only intake. See
[temporary callback setup](../commerce/payluk-webhook-discovery.md).

Payluk `PAYLUK_STAGING_CAPTURE_ENABLED` defaults to false and requires staging
reconciliation plus a feasible `PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS` (default
120, bounded 30–600). This enables durable read/evidence work only, not payment
application. Compose uses the corresponding `MP_` names. See
[capture workflow](../commerce/payluk-capture-checkpoints.md).

Payluk valid-unpaid polling uses `PAYLUK_CAPTURE_PENDING_INTERVAL_SECONDS`
(default 300) and `PAYLUK_CAPTURE_PENDING_WINDOW_SECONDS` (default 86400), with
matching `MP_` Compose variables. These do not raise the provider failure retry
limit. See [funding discovery](../commerce/payluk-funding-discovery.md).

Verified escrow monitoring is opt-in through
`PAYLUK_STAGING_SETTLEMENT_POLL_ENABLED`, with
`PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS` (900) and
`PAYLUK_SETTLEMENT_POLL_WINDOW_SECONDS` (2592000). Compose uses matching `MP_`
names. See [settlement monitoring](../commerce/payluk-settlement-polling.md).

`PAYLUK_STAGING_BUYER_WALLET_ENABLED` defaults to false, requires staging capture
and reconciliation, and is rejected in production. Compose uses
`MP_PAYLUK_STAGING_BUYER_WALLET_ENABLED`. It enables approved full held-escrow
refunds and separately confirmed buyer withdrawals; it does not solve original
fee shortfalls or establish partial/released-escrow capabilities. See
[buyer refund wallet](../commerce/payluk-buyer-wallet.md).

### Bound commission monitoring (staging)

`PAYLUK_STAGING_COMMISSION_POLL_ENABLED` defaults to false and requires staging application/reconciliation. `PAYLUK_COMMISSION_POLL_INTERVAL_SECONDS` defaults to 900; `PAYLUK_COMMISSION_POLL_MAX_STALENESS_SECONDS` to 3600; `PAYLUK_COMMISSION_POLL_WINDOW_SECONDS` to 2592000. Freshness must cover interval plus read timeout. Compose uses matching `MP_` variables in the shared Payluk environment. Existing account-wide request budgeting, leases, timeouts and verification-attempt limits apply. Persisted monitoring holds remain effective if the flag is disabled. See [operational scope](../commerce/payluk-commission-polling.md).

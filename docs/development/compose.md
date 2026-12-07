# Development Compose stack

F-03, 2026-10-20. This is a local single-node development topology, not a managed
production deployment or evidence of business workflow completion.

## Start

From Backend, with Frontend checked out as the sibling `../Frontend` directory:

```sh
.venv/bin/python scripts/init_compose.py
chmod -R a+rX ops/observability
# Core: PostgreSQL, Redis, RabbitMQ, local email inbox
docker compose --env-file .env.compose -f compose.dev.yaml up -d --wait
# All services, including migrations, API, worker, built frontend, search and telemetry:
docker compose --env-file .env.compose -f compose.dev.yaml \
  --profile app --profile search --profile observability up -d --build --wait
```

The initializer creates fresh local-only signing, broker and Grafana credentials
with mode 0600 and refuses to overwrite an existing file. `.env.compose` is ignored;
`.env.compose.example` documents names/overrides and contains no credentials.
Existing `.env` credentials are neither imported into containers nor overwritten.
Nonsecret observability files must be readable by the images' non-root users;
the explicit chmod handles this cloud workspace's restrictive umask.

Cloud builds additionally use `-f compose.cloud.yaml` and, when the home buildx
cache is read-only, `BUILDX_CONFIG=/tmp/martsplaza-buildx`. The cloud override mounts
`CODEX_PROXY_CERT` as a BuildKit secret for dependency installs and Next font fetches.
No certificate is baked into the runtime image and TLS verification stays enabled.
Read the cloud runtime Docker instructions before using this override elsewhere.

Profiles can be combined: no profile starts core services; `search` adds
Elasticsearch; `observability` adds the telemetry backends and readiness probe;
`app` adds a one-shot migration, API, minimal Celery transport worker and production
frontend. For routine coding, use core plus only needed profiles and host dev
servers. Do not start a host API/frontend on ports already used by containers.

## Pinned components / memory caps

| Service | Selected image/runtime | Cap MiB |
| --- | --- | ---: |
| PostgreSQL | Existing postgres:16 image | 512 |
| Redis | Existing redis:7 image | 128 |
| RabbitMQ | 4.1.6-management-alpine | 256 |
| Mailpit | 1.27.10, local captured email | 64 |
| Elasticsearch | 8.19.5, JVM heap 512 MiB | 1280 |
| API | Python 3.14.8, hashed dependency lock | 512 |
| Migration job | Same API image, exits after upgrade | 256 |
| Dispatcher | Same API image, persisted deadline/outbox poller | 128 |
| Critical worker | Same API image, Celery solo/concurrency 1 | 384 |
| Dialogue / notification / search workers | Independent execution lanes | 256 each |
| Search indexer | Same API image, leased projection poller | 192 |
| Frontend | Node 24.22.0, npm lock | 256 |
| Admin | Separate staff interface and same-origin API proxy | 128 |
| Collector | contrib 0.137.0 | 192 |
| Prometheus | 3.7.1 | 128 |
| Loki | 3.5.7 | 192 |
| Tempo | 2.9.0 | 384 |
| Grafana | 12.2.0 | 256 |
| Alertmanager | 0.28.1 | 64 |
| Aggregate observability readiness probe | Python 3.14.8-alpine | 64 |

Current configured ceiling: 6144 MiB across all services and optional profiles,
including the exited migration job, admin and local Mailpit inbox. The remaining
2 GiB in an 8 GiB environment is reserved for the host and development tools.
The Elasticsearch container cap is 1280 MiB with its existing 512 MiB JVM heap;
this brings the expanded stack back within that budget without changing ports.
Container limits are ceilings, not measured consumption or production sizing.
These are
compatibility pins, not production image/security approval. Enforced image scans
and release security work remain open. F-04 now supplies the outbox/DLQ/deadline skeleton; domain handlers still arrive
in their owning slices. See [durable execution](../implementation/durable-execution.md). Application instrumentation belongs to
F-05. Do not infer that starting a worker guarantees durable business execution.

## Endpoints and data

All published ports bind `127.0.0.1`; never expose the development bridge publicly.

| Endpoint | Default address / access |
| --- | --- |
| API/OpenAPI | localhost:8000 /openapi.json and /docs |
| Frontend | localhost:3000 |
| PostgreSQL / Redis | localhost:5433 / localhost:6378 |
| Local captured email | localhost:8025 (SMTP localhost:1025); messages stay local |
| RabbitMQ AMQP / administration | localhost:5672 / localhost:15672; user martsplaza, generated local password |
| Elasticsearch | localhost:9200; auth disabled for isolated local development only |
| Grafana | localhost:3001; user admin, generated local password |
| OTLP gRPC / HTTP | localhost:4317 / localhost:4318 |

Prometheus, Loki, Tempo, Collector health and Alertmanager have no host ports;
Grafana has preprovisioned private-network datasources. Grafana/Rabbit admin APIs
reject anonymous access. Use the credential file locally; never paste its values
into logs, tickets or source control. No external alert receiver is configured:
Alertmanager's local receiver demonstrates routing without messaging real people.
Built-in Grafana datasources work without external plugin downloads; optional
external fetches need the runtime's configured CA trust if enabled.

Named volumes preserve existing `backend-postgres-data` and `backend-redis-data`;
new volumes hold broker, search and telemetry data. `stop` preserves volumes.
`down -v` destroys data: do not use it for routine restarts. Changing an environment
password does not rotate an already initialized database/broker account.
Telemetry retention is 24 hours where configured; this is development storage,
not the durable application audit trail. No real user payloads belong in smoke data.

The aggregate `observability-health` container probes each backend's actual HTTP
readiness, including distroless images that contain no shell/curl. Other services
have native health checks. API/worker wait for successful migration and relevant
healthy dependencies. `NO_PROXY` retains the session configuration and appends
only Compose service names/loopback so internal calls do not enter the egress proxy.
Grafana's local-only wget health check disables proxy use for its loopback target.

## Configuration / managed replacements

`.env.compose.example` lists `MP_*` overrides. Database hosts/TLS, Redis/broker URLs,
search URL/API key, queues, host ports and browser origins resolve into validated
application settings. CA paths must be mounted by an explicit local override file.
Managed endpoint substitutions were structurally verified without connecting to a
real provider. Endpoint configuration alone proves neither provider capabilities
nor network permissions. Production orchestration must replace local dependencies
and configure `ENVIRONMENT=production`, verified TLS, HTTPS origins and secrets.

`MP_BROWSER_API_URL` is a public Next build argument. Changing it requires rebuilding
the frontend image; never use it for credentials. Server infrastructure endpoints
are runtime environment configuration. A same-origin/BFF topology is finalized in
D-01. This development Compose file is not a production deployment manifest.

## Verification and budgets

```sh
.venv/bin/python scripts/run_verification.py --integration
.venv/bin/python ops/verify_dev_stack.py
docker compose --env-file .env.compose -f compose.dev.yaml ps --all
```

The infrastructure smoke script uses loopback, optional `MP_*_PORT` overrides,
a unique disposable search index and synthetic OTLP records. It verifies HTTP
readiness, rejected anonymous administration, search writes/reads/deletion, OTLP
acceptance and a trace reaching Tempo. It does not contact live payment/email
providers, seed a real account, or prove application instrumentation/negotiation.

Observed cached-image startup: 77.8 s from stopped containers/preserved volumes;
image pulls/builds excluded. At that point 14 running containers used approximately
1992 MiB aggregate Docker working set. Caps total 5408 MiB against the workspace's
8192 MiB limit. These are idle/synthetic observations, not peak/throughput guarantees.
The full workspace cgroup was about 7.79 GiB including substantial reclaimable image
filesystem cache; do not equate the container working-set sum with total machine
consumption. Prefer smaller profiles while building or using browsers.

### Cloud VFS / 32 GiB disk limitation

This workspace uses Docker VFS, which duplicates image layers and container root
filesystems. Unpacking/building while all profiles were up exhausted its 32 GiB
disk; builds must be separated from the full running stack. Never disable package
signature, certificate or Elasticsearch disk-watermark checks to work around it.

The normal committed Compose file retains upstream pins. This session recovered
space by locally repacking Elasticsearch, Grafana, RabbitMQ and Collector images,
preserving entrypoint/user/environment metadata and named volumes. An ignored
`compose.vfs.yaml` selects these local derivatives with no remote pulls. They have
different image identities and are not production/attested upstream artifacts.
Use `-f compose.vfs.yaml` in this workspace's startup/stop commands. Do not publish
those local derivatives. Prefer more disk or a suitable supported storage backend
for a fresh full-stack development environment; do not change the managed daemon's
storage driver in place.

`ops/repack_vfs_image.py SERVICE` is a dry run. Its `--execute` path requires a
stopped matching development container and the selected upstream image; streams an
export/import, writes the ignored override, removes only that stopped container
and original image, and never removes volumes. It permits only the four new
services above. It is optional environment maintenance, not an app dependency.

For build space, stop/remove **only new app/search/observability containers** while
preserving their named volumes, build images sequentially, then reclaim this
session's unused build cache and restart. Never delete the existing database or
Redis volumes. The exited migration container can be removed after success;
Compose recreates it on the next full startup. This session ended around 26/32 GiB
used after cleanup, so disk remains a material local constraint. Monitor it before
another full build. See F-03 evidence for failures, recovery and exact limits.

F-04 operational update: Elasticsearch was briefly paused for disk headroom, then
restored after cleanup; all profiles are running at final verification. Use the durable-execution runbook for current worker,
dispatcher, retry and queue-version settings. The 77.8-second/5408-MiB measurement
below remains the earlier F-03 snapshot, not a new F-04 capacity assessment.


F-05 instruments API/worker/dispatcher with bounded OTLP HTTP exports. The
Collector now needs 256 MiB with the privacy transform and SDK metrics enabled;
the total includes its additional 128 MiB. This is a resource budget, not a new
load/capacity or startup benchmark. Follow the [diagnostics runbook](../implementation/observability.md)
for dashboard, alerts, synthetic checks and remaining workflow coverage. During
F-05, a full canonical backend build and final source-only refresh passed, but
VFS restore exhausted disk until the local backend image was also repacked.
The local backend image is disposable; production continues to use `Dockerfile`.
Never delete data volumes to make build space. Unused task build-cache cleanup
must use `BUILDX_CONFIG=/tmp/martsplaza-buildx` in this managed environment.

## D-01 browser cutover

Rebuild API/worker/dispatcher and frontend together, then let `migrate` complete
before starting the API. The migration head is `b97c2365d4f8`. Existing PostgreSQL
and Redis volumes are retained. No production deployment is part of this change.
Browser calls go through the frontend origin to `/api/v1/`;
`MP_API_INTERNAL_URL` selects the runtime upstream (default `http://api:8000`).
No browser API build argument is needed. Configure exact `MP_FRONTEND_URL` and
`MP_CORS_ORIGINS` for the browser origin. Optional Google callback registration
must use the frontend origin's `/api/v1/auth/google/callback`. Provider settings
are listed in `.env.compose.example`; do not commit actual secrets.

The same-origin HTTP proxy does not handle WebSocket upgrades. A production
ingress must route the `/api/v1/orders/notification/` upgrade path to the backend
while retaining the browser cookie/origin. Backend realtime authorization and
revocation are tested; the notification UI/ingress rollout remains later work.

Tempo's local limit is now 512 MiB after the long-running 256-MiB container
repeatedly exhausted its cgroup. Defaults `MP_TEMPO_GOMEMLIMIT=320MiB`,
`MP_TEMPO_GOGC=50`, `MP_TEMPO_GOMAXPROCS=2` bound Go heap/concurrency. The full
profile has 5920 MiB of configured limits including the one-shot migration. This
is a development sizing fix, not a sustained-load capacity result.

## D-03 public search and media

Current migration head: `d03a742c81ef`. The app profile now includes a separate
192-MiB indexer; include the search profile as in the full startup command above.
Total configured limits are 6112 MiB including the exited migration job. This
leaves the existing limited host headroom and is not a new capacity approval.
The API persists local product derivatives in the `public-media` volume, initialized
with nonroot ownership by the image. Never remove named volumes for an app refresh.

See [projection/media contract](../search/projections-and-media-v0.1.0.md) for
rebuild/reconciliation, retries, privacy and cache/retention limits. `/inventory`
accepts product photos and `/explore` exercises public text/store/category search.
The full social feed/exclusive storefront and complete SEO work remain E-01/E-06.
The old generic anonymous storage routes are no longer mounted. Private dispute
uploads and store-logo migration are not part of this product-photo pipeline.

## Registration and email when testing locally

The development stack now includes Mailpit: it captures email without sending to
real inboxes. Open **http://localhost:8025**, register in the frontend at
**http://localhost:3000**, open the verification email in Mailpit, and follow its
link. After verification, sign in. A registration 201 acknowledges account creation,
not mailbox delivery. For an account already created, use resend verification;
registering the same address again deliberately does not send another link.

For an existing `.env.compose`, replace any old SMTP entries with:

```dotenv
MP_SMTP_HOST=mailpit
MP_SMTP_PORT=1025
MP_SMTP_SECURITY=none
MP_SMTP_FROM=no-reply@martsplaza.test
MP_SMTP_USER=
MP_SMTP_PASS=
MP_FRONTEND_URL=http://localhost:3000
```

Then rebuild/recreate the API and start the inbox (once the application stack is up):

```sh
docker compose --env-file .env.compose -f compose.dev.yaml up -d --build api mailpit
```

If running FastAPI directly on your computer, use `SMTP_HOST=127.0.0.1`,
`SMTP_PORT=1025`, `SMTP_SECURITY=none`, `SMTP_FROM=no-reply@martsplaza.test`, blank
`SMTP_USER`/`SMTP_PASS`, and `FRONTEND_URL=http://localhost:3000` in its ignored
`.env`; start `mailpit` with Compose and restart the host API. Containers use
`mailpit` as hostname; a host process uses loopback. Use the same browser hostname
throughout to preserve cookie/CSRF behavior. Mailpit messages are ephemeral and
its unauthenticated UI/SMTP ports bind only to loopback. Do not expose it publicly.

For real delivery instead, configure all `MP_SMTP_*` variables for the provider:
port **465 → `MP_SMTP_SECURITY=tls`**, port **587 → `starttls`**,
`MP_SMTP_HOST`, `MP_SMTP_USER`, `MP_SMTP_PASS` and an authorized `MP_SMTP_FROM`.
The host API uses the corresponding names without `MP_`. Certificate validation
remains enabled; plaintext SMTP is rejected in production. Changing an environment
file requires API recreation/restart. Check `docker compose --env-file .env.compose
-f compose.dev.yaml logs --tail=100 api` for `SMTP delivery failed` or
`SMTP is not configured`; logs intentionally omit recipient, token and credentials.
SMTP acceptance is still not a guarantee of arrival: check provider suppression,
spam and sender verification if using real mail. Durable retry delivery remains
notification-module work.

### Diagnosing a verified account that still cannot sign in

The public `Invalid email or password` response covers incorrect credentials and
inactive/deleted accounts. With a correct password, an active but unverified
account is directed to verification. Resetting a password does not silently
verify the email. Do not disable verification or edit
password hashes to work around it. The source script
`scripts/diagnose_local_auth.py` can check a local account interactively without
writing anything. For a container API, copy the script then run it with a TTY:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml cp scripts/diagnose_local_auth.py api:/tmp/diagnose_local_auth.py
docker compose --env-file .env.compose -f compose.dev.yaml exec api venv/bin/python /tmp/diagnose_local_auth.py
```

Enter credentials only at the prompts. Share only booleans, never passwords or
hashes. A found account with password_matches=true must also be verified, active
and not deleted. False account_found may mean the frontend/API uses another
local database; a password mismatch needs checking the account/email and actual
stored credential, rather than changing session/cookie security. The script is
restricted to development/local database hosts. For host API development, run
`.venv/bin/python scripts/diagnose_local_auth.py` with the same configuration as
that API.

After updating source, rebuild both API and frontend; restarting an old image does
not install fixes. For a failing fresh Google callback, inspect X-Auth-Error and
safe API events. google_client_configuration points to client ID/secret setup;
google_code_rejected requires a fresh code and matching authorized redirect URI;
google_tls_failed points to verified CA configuration. A generic exchange failure
needs further investigation. Never share callback URLs/codes/cookies or disable
TLS, state, PKCE or nonce checks. Matching an existing password account requires
explicit linking work; the platform intentionally does not silently link by email.


## Store setup review corrections (2026-10-21)

Host PostgreSQL/Redis defaults remain your chosen 5433/6378. Containers still
listen on 5432/6379; mappings now connect those correctly. Existing MP_POSTGRES_PORT
and MP_REDIS_PORT overrides remain supported. Host APIs use the published ports;
container APIs continue using postgres:5432 and redis:6379. For host verification
against this default stack, set TEST_DB_PORT=5433 and
TEST_REDIS_URL=redis://127.0.0.1:6378/15 (always the isolated verification DB15).

Location suggestions now use authenticated same-origin /api/locations, with a
five-second provider timeout and bounded response size. Configure
MP_PLACES_API_URL and MP_PLACES_API_KEY in ignored .env.compose; host Next servers
use PLACES_API_URL and PLACES_API_KEY. Provider responses must supply arrays of
{name} objects, directly or under data, at /states and /states/{state}/lgas.
Existing MP_NEXT_PUBLIC_API_KEY is accepted only as a deprecated Compose input
alias for the server-only key. It is no longer a Docker build argument or returned
by /api/config. Remove NEXT_PUBLIC_API_KEY from host frontend configuration; use
PLACES_API_KEY instead. Suggestions are optional: merchants can always type state
and LGA, and changing state clears the old LGA. No location-provider calls are
made directly by the browser. Countries beyond the Nigeria release need their own
adapter; unsupported country selections receive no inferred suggestions.

Store creation no longer truncates address text: combined location must fit 250
characters, otherwise the merchant gets an error before a create request. The
logo step creates the store before optional upload and retains its new identity
for retry; an existing owner can revisit /store-logo after reload. Skip creates
the store without uploading. A finished flag prevents the cleared draft triggering
another setup redirect. The ready screen links to the implemented inventory UI.

Store logos use the same bounded JPEG/PNG/WebP decoding, metadata stripping, WebP
derivatives and configurable local/S3 storage as product images. The new
`/api/v1/media/merchant/store-logo` route is
cookie/CSRF and owner protected, requires an active store and accepts no bucket,
object key or owner ID. The previous anonymous storage router remains unmounted.
Public reads check the current active store's logo link; replacements/revocations
make old asset reads unavailable, subject to the existing finite public cache.
Migration s01d054ab31bc makes product_id nullable for store-owned assets and adds
store-delete cascading. Its downgrade deliberately fails if logo rows remain:
back up/migrate those records explicitly before requesting a rollback. It never
silently deletes merchant media. The migration applies automatically before API
startup after rebuilding the app profile.

## PricePal model configuration

Gemini is selected for development. Add `MP_PRICEPAL_MODEL_API_KEY` only to the
ignored `.env.compose`, explicitly enable `MP_PRICEPAL_MODEL_CHAT_ENABLED=true`
if an older local override disables it, then rebuild/migrate/recreate the API,
worker and dispatcher. Without a key, the API starts and the assistant safely
stays unavailable. See [model operations](../pricepal/model-operations.md) for
exact commands, limits, dashboards and local synthetic evaluation.

## Guest conversations and account carry-over (R-01)

After pulling both development repositories, rebuild the matching app services:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml \
  --profile app --profile search --profile observability up -d --build --wait
```

The app migration job must successfully reach `r01a20261108a` before the updated
API/worker accept guest conversation work. Keep your existing local port values.
This migration preserves registered participant IDs and encrypted messages while
introducing stable guest participants and immutable account claims. Do not mix
new guest producers with old account-only workers. A downgrade after guest
history exists is deliberately refused; see
[the guest continuity contract](../implementation/guest-conversations.md).

To check locally, add a product to the guest cart, use **Talk price**, exchange
messages, then sign in or create/verify a buyer account from the conversation.
The cart, conversation and valid offers should remain available. Accepting an
offer still requires sign-in and explicit confirmation; guest chat alone never
creates an order or reserves inventory. Use a fresh private window to verify
that a different visitor cannot read the conversation.

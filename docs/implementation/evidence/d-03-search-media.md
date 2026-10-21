# D-03 — Elasticsearch projections and public product media

Date: 2026-10-20 UTC. Result: verified locally. Pushed bases: Backend `4979c30`,
Frontend `cab3d96`. D-03 remains an uncommitted local change, not a deployment.
Exact working source and runtime image identities are recorded in the
[source manifest](d-03-source-snapshot.json). [Service snapshot](d-03-services.txt).
[Protocol/runbook](../../search/projections-and-media-v0.1.0.md).

## Acceptance

1. Passed: explicit strict versioned public mapping, bounded text/category/store
   requests and exact store UUID scope. Private minima, exact stock/history,
   customer identities, account/payment information, chat and evidence are not
   projection fields. Search returns IDs/revisions to a database rehydration
   boundary; poisoned source fields, stale revisions and suspended/unpublished
   stores cannot become response content. Search failure returns 503/Retry-After.
2. Passed: PostgreSQL catalog/store triggers commit revision and ID-only outbox
   intent together. Worker requests projection without external I/O; a separate
   leased/retrying indexer performs bounded ES calls. Persistent tombstones and
   external revision fencing reject reordered stale writes. A registered new
   generation receives backfill/dual writes, then atomic alias cutover. Rebuilds
   are serialized; dead-builder generations are retired on replacement rebuild.
   Reconciliation repairs out-of-band corruption using a fresh generation.
   Tested real rollback, publication/deletion, duplicate/reordered writes,
   outages/backoff, concurrent modification at cutover, exact store scope and
   reconciliation after manual document deletion.
3. Passed: merchant-owned product image upload/revocation, generated UUID/finite
   width paths, bounded request/file/pixels/concurrency, content-decoded
   JPEG/PNG/WebP, rejected SVG/PDF/GIF/invalid/animated/oversized content, metadata
   stripping and bounded WebP derivatives. Arbitrary product image URLs are
   rejected; unmanaged historical links do not enter public DTOs/projections.
   Current publication/link/store/asset checks protect new image reads. Private
   evidence has no purpose, bucket/key or URL input path into this pipeline; no
   private evidence uploader is implemented here. Cross-merchant writes fail.
   Cookie-free public-image proxy caching is finite and separate from private
   no-store API behavior. A real browser uploads and displays an image, verifies
   cache/no Set-Cookie behavior and searches/filter-scopes the resulting product.

## Executed verification

Environment: managed cloud, Python 3.14.8/Pillow 12.3.0/Node 24.22.0/Next 16.4.2,
Playwright 1.64.1/system Chromium. Tests target backend_verify, Redis DB15 and
isolated RabbitMQ vhost/queues. Elasticsearch tests generate unique verify-d03
indices; browser tests use a run-specific verify-browser prefix and remove their
own generations, data and files. Provider calls remain blocked and credentials
are cleared by the isolation configuration. S3 access was not exercised against
an external account; local media storage is the verified runtime adapter.

| Check / command | Result |
| --- | --- |
| `.venv/bin/python scripts/run_local_broker_verification.py` | 146 passed, no skips; full final suite includes real ES and broker checks |
| `MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e` | 5 passed; identity plus inventory/media/search through actual BFF/backend |
| `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e` | 3 baseline browser checks passed |
| `npm run type-check` | Passed |
| `NODE_EXTRA_CA_CERTS="$CODEX_PROXY_CERT" npm run build -- --webpack` | Passed; includes `/explore` and authenticated inventory |
| `npm run lint:baseline` | Passed with unchanged 13 inherited errors/1 warning; full lint still fails |
| Fresh disposable database: Alembic head → ca8d3476e5f9 → head | Passed; fresh complete migration and D-03 downgrade/re-upgrade; scratch DB removed |
| Canonical backend dependency Docker build with proxy CA | Passed after Pillow lock update; later nonfunctional bytecode removal exercised in a dependency-checked local runtime refresh |
| Full Compose profiles with cloud/VFS overrides, `up -d --no-build --wait` | Passed; migration exited 0 and all 16 long-lived services ready |
| `docker exec -i backend-api-1 venv/bin/python - < ops/verify_d03_flow.py` | Passed; real normal-dev outbox → broker → worker → indexer → search, public media volume, immediate unpublication denial; own synthetic data cleaned |
| Runtime changed API hashes / image IDs / frontend BUILD_ID | Recorded; all 20 changed API files matched the host snapshot |
| Collector Prometheus export | Search pending and oldest_pending metrics present |
| Tracker validation and `git diff --check` in both repos | Passed |

The runtime smoke is intentionally separate from the isolated test suite and has
explicit development/Compose/local-storage/local-broker/search guards. It briefly
creates its own synthetic records in the normal local development database and
cleans only those IDs and files. No payment/email/Google/AI provider is contacted.
The retained indexed record is a minimal hidden tombstone, not a product/customer.

## Resource failures, recovery and limits

The 32-GiB Docker VFS filesystem duplicates layers/container roots. A full image
refresh reached 98% disk usage; ES index creation also failed in a later full
suite while the exited migration container/build artifacts reduced free space
below its normal disk watermark. These were real failed attempts, not passes.
After removing only disposable app containers, task build cache/old image layers,
redundant build artifacts and the successful exited migration container, the
final suite passed all 146 checks. PostgreSQL/Redis and other named data volumes
were never deleted, and Elasticsearch watermark checks were never disabled.
Runtime bytecode caching is disabled and precompiled dependency bytecode omitted
to reduce repeated VFS storage. This trades some cold import work for disk space.
The canonical image still uses the normal full Dockerfile; local flattened image
identities and the source-only refresh are development artifacts, not attestation
of a clean final production image build.

All 16 long-lived services were healthy at final capture; the completed migration
container was removed for disk headroom. Approximately 4.9 GiB remained at the
last cleanup observation. The configured full-profile limit is 6112 MiB, including
the exited migration job. Historical cgroup OOM-kill count remained 338 and the
retained Tempo restart/capacity issue remains open as LOCAL-01/R-02. These idle/
synthetic checks do not establish sustained upload/search/queue capacity or
production memory/disk sizing. More cloud disk headroom is needed before another
full build/rebuild. No production deployment, external provider/capability check,
new dependency vulnerability audit, security sign-off or release gate approval is
claimed.

Remaining module/release work includes complete feed/storefront/SEO UX,
moderation, private evidence, store-logo migration, object retention/GC, managed
S3/CDN integration, tuned alerts/SLOs, provider contracts and sustained-load/security
acceptance. Already-public cached bytes cannot be retroactively erased; the
finite default 300-second TTL and CDN purge policy are part of the documented
revocation limitation. Private evidence must use a future separate restricted
pipeline, not this public product asset path.

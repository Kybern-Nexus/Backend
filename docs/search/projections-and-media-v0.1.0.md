# D-03 public discovery and media contract

PostgreSQL is authoritative. Elasticsearch holds an explicitly allowlisted public
projection, never merchant minimum prices, exact balances, SKU/history, customer
identities, chats, payment/account data or dispute evidence. This is the D-03
foundation; the complete marketplace feed/storefront and SEO acceptance remain
E-01/E-06. `/explore` is a basic review surface, not those completed experiences.

## Projection protocol

Migration `d03a742c81ef` adds durable product revisions, index generations and
purpose-bound product image records. PostgreSQL triggers on products, variants,
units and stores atomically increment the product revision and emit an ID-only
`catalog.project` outbox event. A rollback also rolls back that event/revision.
Hard product deletion retains a revision/tombstone without a parent foreign key.
Outbox/inbox publication, retries and dead-letter handling use the existing F-04
mechanism. The worker handler only advances the requested revision in PostgreSQL;
it performs no Elasticsearch calls inside a business transaction.

The separate indexer leases due records with SKIP LOCKED. It reads a consistent
repeatable-read public snapshot, writes with external_gte revision fencing, then
acknowledges only its own lease. An uncertain acknowledgement can be replayed.
Failures retain the intent and use bounded exponential delay up to 300 seconds;
there is no terminal deletion of projection state. Expired leases can be reclaimed.
Tombstones are persistent documents with visible=false, rather than ES deletes
whose version tombstones expire. Older events cannot resurrect an unpublished or
hard-deleted product. Broker dead letters still need operator review/replay; the
search pending metric compares indexed to authoritative revision to expose gaps.

A pinned PostgreSQL session advisory lock coordinates generation selection and
alias cutover, independently of catalog writers. Online rebuild registers a new
building generation; indexers dual-write active/building generations. Backfill
versions cannot overwrite newer writes. The read alias switches atomically after
refresh. A second advisory lock serializes complete rebuilds. A replacement
builder retires a dead builder's unfinished generation before starting again.
A crash between ES alias change and the DB generation commit is repaired by the
next indexer startup using the committed active generation. Retired indices are
retained for operator inspection, not automatically deleted. Remove only exact
retired names after verifying no alias references them; capacity/retention remains
an operational responsibility. Do not delete active indices manually.

Reconciliation rebuilds a fresh generation, also repairing missing/extra documents
and out-of-band version corruption. On startup a missing active physical index is
recreated and all authoritative revisions are requested again. Changing an index
prefix or endpoint is configuration; generation names are scoped to that prefix.
Only one configured projection destination/prefix should be operated per database
at a time because acknowledgement state is shared.

`GET /api/v1/search/products` accepts bounded plain text q, an exact store UUID,
an exact category, page and size. It never accepts arbitrary Elasticsearch DSL,
hosts or index names. `_source` only supplies IDs/revisions: responses rehydrate
public DTOs from PostgreSQL in a repeatable-read transaction, recheck publication,
store status/deletion and exact scope, and omit stale revisions immediately.
Consequently a page can contain fewer hits while indexing catches up. Availability
is advisory; quotes/stock/payment remain authoritative. Search outages return 503
and Retry-After, not a silent alternate search implementation.

## Product images

Only an authenticated owning merchant can upload to
`POST /api/v1/media/merchant/products/{product_id}` with multipart field `file`.
The standard cookie/Origin/CSRF boundary applies. Other merchants cannot attach
or revoke the asset. The old generic anonymous `/api/v1/storage` router is unmounted.
Product create/update cannot accept arbitrary nonnull image URLs. Old unmanaged
URLs remain historical database values but never appear in catalog/search DTOs.

Inputs are bounded to 8 MiB by default, including a bounded multipart envelope;
decoding is limited to 16 million pixels and one concurrent operation per API
process. Only nonanimated JPEG/PNG/WebP are accepted by decoded content. SVG,
PDF, GIF, invalid and oversized images are rejected. The pipeline applies EXIF
orientation, copies pixels into a fresh RGB canvas, strips metadata, and emits
WebP derivatives bounded to 320/768/1600 pixels without upscaling. Pillow is
hash-locked. Images with transparency receive a black RGB background in this
initial implementation; content moderation and transparency controls are later
product work. Limits are not proof of sustained upload capacity.

Keys are server-generated public/catalog/UUID/width.webp; callers cannot select a
bucket, object key, filesystem path or evidence purpose. Assets belong to a store
and product. Local disk and S3-compatible object adapters are selected by settings;
S3 credentials/endpoints/bucket are separate from inherited legacy R2 settings.
For S3-compatible region selection use MP_MEDIA_S3_REGION in Compose (auto for
R2; the actual AWS region for AWS) or AWS_DEFAULT_REGION in a managed environment.
Use a dedicated bucket for public catalog content, ideally with origin-only access
through this service. Never put private evidence in that bucket or expose its raw
object origin as an authorization bypass. This pipeline does not implement private
dispute uploads, store logo upload, malware/moderation review or PII recognition
inside an otherwise valid product photo. Private evidence gets its own future
restricted pipeline; it cannot be passed as a URL or bucket/key to this API.

Objects are written before the database link commits. Failures can leave orphan
objects; only a committed current asset link is served by the API. Replaced/revoked
objects are retained until operator garbage collection. Inventory price and stock
transactions do not depend on successful image storage. Upload currently holds the
product/store authorization lock while transforming/writing; keep bounded I/O and
review concurrency before launch. Merchant uploads do not have a command-ID retry
protocol; an uncertain response can produce an extra retained asset, not a stock
movement. Retention/backup/GC, managed S3 capability checks and capacity testing
are release work, not implied by local success.

Public GET is /api/v1/media/public/{asset_id}/{320|768|1600}.webp and checks current
product publication, active store, current product link and asset revocation.
Errors and authenticated API traffic are not shared-cacheable. The browser BFF
strips cookies for this exact finite public image route, forwards public caching
only for successful WebP responses, and does not forward Set-Cookie there.
Everything else keeps the D-01 private/no-store behavior. The frontend uses a
custom Next Image loader for these bounded derivatives, fixed layout dimensions,
responsive sizes and lazy loading, avoiding a second long-lived optimizer cache.
Image URLs are normalized to the frontend's same-origin public proxy; a CDN may
front that route/site without exposing private upstream APIs. There are no
hardcoded R2 host allowlists. Cache TTL defaults to 300 seconds, configurable up to
3600. Revocation stops new origin reads immediately but cannot erase bytes already
received or cached; CDN configurations must respect that TTL and purge rules.
Drafts have no public preview, even for their owner.

## Development and operations

Start the stack as in `docs/development/compose.md`; the app-profile indexer depends
on the search-profile Elasticsearch service, so select both profiles. The migration
runs before API/worker/indexer. The API's public-media named volume is writable by
the nonroot application user and survives container recreation.

From Backend:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml \
  --profile app --profile search --profile observability up -d --build --wait
# Rebuild or repair the configured public projection while the indexer is live:
docker compose --env-file .env.compose -f compose.dev.yaml exec indexer \
  venv/bin/python -m api.modules.search.pump rebuild
docker compose --env-file .env.compose -f compose.dev.yaml exec indexer \
  venv/bin/python -m api.modules.search.pump reconcile
```

For cloud VFS include the documented cloud/VFS overrides. A healthy indexer
heartbeat means its process loop is alive, not that Elasticsearch is available or
index lag is zero. Observe search.project completed/failed operation counts/timing,
search pending/oldest_pending gauges and existing outbox/dead-letter metrics.
media.transform is measured with the finite telemetry operation vocabulary. No
query, filename, content, object URL, customer ID or private floor is a metric label.
The indexer service name is martsplaza-indexer. Product-level dashboard/SLO alert
threshold tuning and release load/capacity/security checks remain open.

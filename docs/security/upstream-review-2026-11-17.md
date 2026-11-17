# Upstream implementation review — 17 November 2026

Scope: Backend `364b80f` / `adadfbb`, Frontend `7e914c6` / `41c925f`,
and the corrective changes recorded with E-R03-012. The incoming commits are
preserved. This is an engineering source/integration review, not an independent
launch security assessment or a deployment approval.

## OAuth and sign-in

The incoming callback dereferenced `existing_session.user`, but BrowserSession
has no such relationship. A repeated callback after successful login could fail.
The original local incident was not captured with its server traceback, so this
is a confirmed reproducible defect rather than proof of its only original cause.

Migration `c03c20261117c` records the exact session produced by a successful OAuth
attempt. A repeat can acknowledge that same active session without redeeming the
code again; another account/session, wrong browser or unrelated state cannot
skip validation. State consumption, PKCE, nonce, verified Google identity and
HTTP-only cookies remain required. User, OAuth identity and session creation are
atomic; a failed session write leaves no orphan account. Stale guest claims run
inside savepoints and cannot block valid sign-in or commit partial ownership
transfers. A real cart conflict is shown as an actionable cart-review error.

Existing-email Google linking remains explicit. Matching email alone does not
silently attach a new Google identity. The login page offers password/reset
access for an existing account; a dedicated authenticated linking feature is
separate work. Google-only and freshly registered users with a valid subject
mapping can use normal Google sign-in. The upstream callback CSRF cache reset is
retained. Fixed errors are shown without provider/query text or apparent success.
No live Google account was accessed during these tests.

## Media, catalog and product editing

Retained S3 region/signature configuration, transport bounds, missing-object
handling, merchant thumbnails/logos and the ten-photo design. Corrected:

- Public media again requires a published product; drafts use the authenticated
  merchant preview route. Logo authorization uses exact managed ownership, not a
  UUID substring. Raw/unmanaged images are not silently fetched by clients.
- Review images require a separate private S3 bucket even outside production.
- Gallery API, database constraint, projection and both editors share the ten
  photo limit (`c03b20261117b`). Destructive gallery downgrade is guarded.
- Transform concurrency is shared and bounded, defaulting to one decoder with no
  blocking wait. Operators can explicitly tune within validated limits.
- New and edited products finish media/variant/stock operations before final
  publication. Uploads send version and command fields; removals fail visibly;
  selected covers are persisted. New variants receive opening-stock movements.
  Partial/uncertain saves require reloading the durable product, preventing blind
  duplicate creation or restocking. Existing stock changes remain inventory
  movements rather than silent overwrites.
- Public images use managed responsive derivatives. Private previews retain
  browser cookies and do not pass through a public image optimizer. The broad
  localhost image-optimizer allowlist was removed.

## Location and discovery

Retained city search presets, manual coordinates, GPS permission/error handling,
public store-location fields and diverse For You ordering. Corrected:

- Exact radius searches require real coordinate pairs and exact distance. They
  never fall back to an entire inferred state or twice the requested radius.
- Bounded aliases cannot match fragments such as `vi` inside unrelated words.
  Explicit merchant state takes priority over inferred text; conflicting textual
  hints are not treated as reliable coordinates.
- State inference never creates physical store pins. Coordinate writes require a
  finite pair; explicit clearing works. Latest remains chronological, and diverse
  ordering has deterministic tie-breaking. Buyer city presets are labelled as
  approximate search centres; invalid manual input cannot reuse an old point.

### Audit already-applied c03a coordinates

Fresh installations now use the repaired state-only c03a backfill. Databases
that already ran the incoming centroid-writing revision are not automatically
rewritten: the old rows have no provenance, so deleting all matching coordinates
could erase a genuine merchant-confirmed pin. Before using those coordinates for
pickup directions, delivery or precise nearby claims, review candidate stores:

```sql
SELECT store_name, location, address, discovery_state, latitude, longitude
FROM stores
WHERE (latitude, longitude) IN (
  (7.2571, 5.2058), (6.4549, 3.6046), (6.5244, 3.3792),
  (9.0765, 7.3986), (7.3775, 3.9470)
);
```

This read-only query flags candidates, not confirmed bad data. Confirm each pin
with its merchant or clear the coordinate pair through the owned location form;
do not execute a blanket deletion. State labels and addresses alone do not
verify a precise pin or earn a verified-store badge.

## Other reviewed UI changes

Caption expansion, sharing layout, cart/chat image fields, merchant navigation
and bounded proxy timeouts were retained. Corrections provide accessible offer
labels, bounded offer messages, truthful clipboard/native-share failures,
keyboard/focus handling, narrow mobile layouts and role selection before buyer
seller-onboarding. Approved visual layouts were preserved.

## Running the update

Apply migrations through `c03c20261117c` before serving the updated API/workers.
No ports or developer credentials were changed. Rebuild the frontend after
pulling the matching frontend commit. Managed S3 review photos need a distinct
private bucket; public product storage is not an acceptable fallback.

Payluk remains default-off and its financial/partner acceptance work remains
open. Engineering checks here do not claim live Google, R2, Payluk or delivery
provider acceptance. Exact validation results are recorded in E-R03-012.

## Validation evidence

- 116 focused PostgreSQL/Elasticsearch/identity/media/discovery/review checks
  passed on a fresh disposable PostgreSQL database. The existing verification
  database was not cleared to force passing global-feed assertions.
- 610 broad nonintegration cases passed.
- Fresh migration, empty downgrade/re-upgrade and retained Payluk rollback guards
  passed through c03c; the new state-only backfill preserves existing pins.
- Frontend production build, TypeScript, unchanged lint allowance baseline and 40 Node cases passed.
- Seven browser baseline cases passed using installed Chromium, including safe
  OAuth error rendering, denied sharing, mobile layout and offer labels.
- A live local-API merchant editor case passed photo/cover persistence,
  publication ordering and visible failure without premature publication.

The first shared-database run exposed stale published synthetic catalog rows from
an earlier failed fixture teardown. It also exposed a real migration regex colon
being interpreted as a SQL bind; that migration bug was fixed. The full suite then
ran against a fresh database without weakening result assertions. Elasticsearch
shard creation initially hit the cloud host's disk watermark; only disposable
review containers and generated frontend build cache were removed. The existing
service's allocation policy/data was preserved, and real search checks passed.
No developer database, provider credentials or normal application images were
reset or deployed. R-03 independent assessment and provider acceptance remain open.

Companion frontend corrective commit: `c756d03`. The tracker records this
review under E-R03-012 without marking independent R-03 assessment complete.

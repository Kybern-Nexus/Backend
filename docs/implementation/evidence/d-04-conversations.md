# D-04 — Store conversations, policy versions and seller control

Date: 2026-10-21 UTC. Result: verified locally. Pushed bases: Backend `53e83ba`,
Frontend `3ea2462` (D-03). D-04 is an uncommitted working-tree change, not a deployment.
Exact source hashes and runtime image identities are in the
[source manifest](d-04-source-snapshot.json). [Service snapshot](d-04-services.txt).
[Contract and runbook](../../conversations/store-context-and-control-v0.1.0.md).

## Acceptance

1. Passed: one ongoing authenticated buyer/store relationship across separate,
   immutable product/variant/unit/quantity negotiation selections. Participant-only
   history access, scoped assistant context and attributable speaker-confirmed
   facts. Dedicated rotating-key AES-GCM encryption binds message/fact scope;
   cross-store access, ciphertext substitution and missing keys fail closed.
   Messages are database-immutable and client-command retries are idempotent.
2. Passed: immutable versioned store defaults and owned-product overrides; ordered
   multiple selling priorities and private preferences. Epochs, fresh control
   tokens and effective policy tokens fence stale commands and assistant results.
   Database guards reject mutable negotiation scope and unfenced control changes.
3. Passed: explicit buyer consent to wait, seller-only exact scoped confirmation,
   expiry/revocation, manual hold, takeover and persisted inactivity handback.
   Pending review, disabled automatic sales and unavailable stores block return.
   Stale/duplicate deadlines cannot resume an old controller. Free chat and facts
   grant no commercial authority. Seller approval creates no accepted deal/order.

## Executed verification

- `.venv/bin/python scripts/run_local_broker_verification.py`: **167 passed**
  (25.56 seconds). Isolated backend_verify, Redis DB15, RabbitMQ verification vhost,
  disposable Elasticsearch prefixes. Includes an actual Celery-worker handback,
  concurrent commands, stale ORM authority, encryption rotation, HTTP authorization,
  consent, private policy boundaries and database immutability checks.
- Frontend `npm run type-check` and `npm run build -- --webpack`: passed using
  Node 24.22.0, Next 16.4.2 and inherited proxy CA trust.
- `npm run lint:baseline`: passed; existing 13 errors/1 warning remain. This does
  not claim a clean full ESLint run. Selected backend Ruff F checks passed.
- `MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e`:
  **6 passed** (35.4 seconds), sequentially after backend verification. Includes
  separate buyer/seller sessions, encrypted history, structured review confirmation,
  manual control, a second negotiation in the same relationship and preferences.
- `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e`:
  **3 baseline browser checks passed** (4.6 seconds).
- Disposable PostgreSQL database: Alembic empty → head → d03a742c81ef → head
  passed; scratch database dropped in finally. Two prior isolated D-04 down/up
  cycles also passed while preserving existing catalog data. Development database
  migration reports **d04b832e91fa**.
- Dependency-pin comparison against D-03 confirmed unchanged runtime pins; crypto
  is now declared directly. Dependency-checked backend source refresh and frontend
  built-artifact refresh were flattened for this cloud's VFS Docker runtime.
  Runtime SHA-256 matched all **14 changed backend API files**; frontend BUILD_ID
  matched the verified host build. No new production image attestation is claimed.
- Full Compose app/search/observability startup with `--no-build --wait` passed:
  **16 long-lived services running**, configured health checks passed, migration
  exited 0 and was removed. API OpenAPI and frontend login return HTTP 200;
  Elasticsearch cluster reports green. Named PostgreSQL/Redis volumes preserved.
- Tracker generation/check and both repository `git diff --check` passed.

## Fixes and limits

Actual worker verification exposed an incomplete ORM registration boundary;
explicit database registry imports now make worker model initialization independent
of HTTP routing. A close/review autoflush ordering bug was corrected so controller
and epoch changes remain atomic. Both are covered by the passing checks. The old
bargaining router is unmounted to prevent bypassing the new control boundary.
Backend and browser integration suites must run sequentially because their isolated
verification database is shared; parallel fixture execution is not supported.

Automated negotiation/model responses, authoritative offer cards, acceptance,
purchase-history context, notification delivery and stock/commerce effects remain
future modules. DEC-05's implemented authority/default rules are documented;
numerical concession, credible-intent and small-gap engine tuning remain DEC-13
for P-01. This evidence does not close financial/provider or launch decisions.

The full profile retains 6112 MiB configured container limits. This cloud's 8-GiB
memory/VFS disk constraints remain LOCAL-01/R-02 capacity findings: cumulative
cgroup OOM kills reached 352 (previous recorded baseline 338), including this work
period. Apps were stopped for builds; no further increase occurred during final
restoration. Build caches and the successful migration container were removed;
final disk use was 84%, below Elasticsearch's low watermark. This is functional
local verification, not sustained-load, recovery, production-capacity or security
certification. Keys remain ignored/uncommitted; production key backup/rotation,
retention and release reviews are still required.

# R-03 rebuilt runtime images — 13 November 2026

Engineering evidence E-R03-010. Both Linux amd64 local candidates pass the image
vulnerability policy with zero reported findings. This does not clear hosted
build/deployment, other architectures or independent security acceptance.

## Diagnosis and changes

A fresh standard build of Backend d4deff9 confirmed that the old cached image was
not the only issue: its current image reported HIGH 121, CRITICAL 3, UNKNOWN 58,
MEDIUM 150 and LOW 125 findings. Debian 13 reduced the OS count but still had
many unfixed blocking records. The supported Alpine 3.24 base had three blocking
OS records with available fixes; the build applies those distribution patches.

105 pinned application dependencies were checked for Python 3.14/Linux amd64
musl wheel support. Only http-ece lacks a compatible wheel and builds a pure-Python
wheel; the actual build succeeds without a compiler. Application dependency
versions/locks are unchanged. psycopg2-binary supplies libpq, eliminating the
extra distribution libpq/Kerberos/LDAP packages. pip and its ensurepip bundle are
removed from the backend runtime; the image scan had identified older vendored
tooling inventory alongside the patched application libraries. No scanner
suppression or ignore-unfixed flag was used.

Both Dockerfiles pin verified multi-platform base manifest digests and retain
non-root users. Frontend keeps Node 24.22.0 and Next standalone production output,
updates Alpine packages and removes global npm/npx/yarn/corepack from runtime.
The minimal server runs directly with node. Python stays 3.14.8. No UI, API,
provider settings, Compose ports or database schema changed.

CI now runs non-root/installer-free runtime checks against the built image before
its vulnerability scan. Native backend dependencies and the standalone frontend
entrypoint are checked. Weekly Docker Dependabot updates are reviewable, without
automerge; Python major/minor and Node major upgrades are excluded from automatic
version proposals. OS variants still require review. See
`../operations/runtime-images.md` for build/maintenance instructions.

## Exact candidates and validation

- Backend source c322b83: image
  `sha256:aa53e0c93abd1d9b33d77044dc3432bfcd224e6a03f06146bf9098ca3190ae13`,
  logical Docker size 318,217,366 bytes (about 22% below the 408,393,455-byte
  fresh baseline). Standard committed multi-stage Dockerfile build passed.
- Frontend source b65d9ec: image
  `sha256:841da89aa1c63e11f631e033d5b0abce683144cc10499f6f9f8c742b45592983`,
  logical Docker size 366,449,761 bytes. Its pinned patched base ran production
  `npm ci` and `npm run build` inside Alpine against a clean tracked-source export.
  Compilation/typecheck passed. The production runtime stage was assembled from
  that fresh standalone/static/public output. Source/runtime recipe hashes are
  recorded. This staged local method avoids VFS layer duplication; the complete
  unmodified frontend Dockerfile still needs hosted CI acceptance.
- Pinned Trivy 0.76.2 policy scans: both clean, zero reported findings at every
  severity, OS not end-of-life. The separate lockfile dependency audit remains
  required; image results are not proof of application-level security.
- Actual runtime probes: non-root users, no pip/npm/npx, required native imports,
  valid standalone entrypoint. Real isolated PostgreSQL SELECT/schema lookup
  passed from the backend image. Alembic upgrade head passed against the existing
  isolated backend_verify schema (not a fresh database migration exercise).
- Both actual candidate containers started; API/openapi/auth-CSRF and frontend
  login endpoints responded. Existing real cookie/logout and merchant SSR browser
  journeys: 2 passed in 23.2s. Synthetic fixture cleanup ran; no screenshots or
  traces, live model/email/payment provider calls, or real customer data.
- Focused CI/scanner checks: 44 passed in 0.21s. Frontend workflow policy checks,
  actionlint 1.7.12, immutable action checks, formatting, exact source hashes,
  secret scans and tracker/coverage checks pass. Full application suites were not
  repeated for unchanged application code; container ABI/startup/browser checks
  address the packaging change.

## Local capacity and remaining acceptance

The shared cloud Docker daemon uses VFS. Full layer copies exhausted workspace
storage during validation, preventing the first browser attempt from writing its
output. That attempt was not counted as a pass. Temporary build cache was cleared,
output moved to scratch and the two-container browser run passed. Verified images
were archived locally (SHA-256 in evidence) before removing only this task's
candidate images/cache, restoring about 4 GiB of workspace headroom. Keep builds
on dedicated workers with capacity reserves, separate from stateful services.
Observability readiness recovered. The existing development worker showed
RabbitMQ pidbox/control-queue creation timeouts and remained an explicit recovery
follow-up; its broker/task-topology checks passed and the task queue was empty.
An official data-preserving vhost recovery command completed, without verified
full worker recovery. Temporary diagnostic hooks were removed; no durable task
queue or message store was deleted. The API/browser passes do not certify job
execution. See the operations guide for the recovery follow-up.

The archive is temporary cloud evidence, not a published/deployed image. Image
IDs, source/recipe hashes, base digests, scanner lock and scan summaries are
committed so validation scope remains reviewable. Current source-only CI changes
do not alter the already-tested Dockerfiles or application input.

Remaining R-03 work includes hosted full image/push/deploy acceptance, arm64,
remaining action/build-tool lifecycle/provider boundaries, branch/CD protections,
GitHub retained-history cleanup and credential revocation, and independent
assessment under R-01/DEC-07. The push vulnerability gate still runs after
publication as documented in E-R03-009; it blocks deployment, not first registry
appearance. No release gate is marked passed by this engineering slice.

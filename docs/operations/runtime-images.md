# Runtime image builds and maintenance

Backend and frontend base images are pinned to multi-platform manifest digests.
Python stays on 3.14 and Node on 24; the current OS variant is Alpine 3.24. Base
stages apply the distribution's available security patches. Dependabot checks
Docker images weekly; Python major/minor and Node major updates require deliberate
review. Review OS-variant changes too. A pin records the base input, not a promise
that future advisories cannot affect it: rebuild and rescan every release.

The backend installs the existing hash-locked Python dependencies. Its compiled
packages have Linux amd64/musl wheels; http-ece builds a pure-Python wheel. No
compiler, distribution libpq or pip is required in the final runtime. The
psycopg2-binary wheel supplies its own PostgreSQL libraries. The frontend builds
Next.js standalone output and copies its public/static files; node runs the
server directly, without npm/npx/yarn/corepack. Both runtimes use non-root users.

Change dependencies through the reviewed locks and rebuild the image. Installing
packages inside a running application container is intentionally unsupported.
Local developer virtual environments are unaffected. Database migrations still
use `venv/bin/python -m alembic`; API/worker entrypoints retain their existing paths.

CI checks the non-root runtime, required native imports/standalone entrypoint and
absence of application package installers before its image vulnerability gate.
The existing source dependency audit remains necessary alongside image scanning.
See `../security/secret-image-controls.md` for exact failure policy and the
registry-publication boundary. Hosted build/push/deploy acceptance is a separate
check from a successful local build.

## Local build prerequisites

Use a dedicated build worker with adequate disk, preferably an overlay filesystem.
Avoid running builds on a shared stateful development host with the VFS driver:
it makes full layer copies and can exhaust disk despite small reported images.
Require at least 8 GiB free scratch space for a combined validation run, more if
other services share the disk. Keep database/broker storage and CI build scratch
separate; monitor free bytes and reserve service headroom before starting.

The November 13 cloud validation hit this VFS limit. The backend completed its
standard Docker build. For the frontend, the pinned patched base ran the exact
production npm ci/build steps against a clean tracked-source export on scratch
storage, followed by the production runtime instructions with compiled COPY
sources. This validated the deployed standalone artifact and browser flow, but
does not claim the unmodified complete frontend Dockerfile ran end-to-end locally.
The normal multi-stage Dockerfile remains the CI path.

Release builds use the committed Dockerfiles, for example:

```sh
docker build --pull --label org.opencontainers.image.revision=YOUR_COMMIT -t YOUR_IMAGE .
```

A development proxy CA can be supplied as a BuildKit secret named `proxy_ca`.
Its trust setting is scoped to build commands; do not copy it into image layers
or disable certificate verification. No application/provider credentials belong
in build arguments. Stop on failed or incomplete scans; do not hide unfixed CVEs.
Current Linux amd64 candidates were checked; arm64 runtime acceptance is pending.

## Development recovery follow-up from this validation

The local worker was observed restarting after RabbitMQ pidbox/control queue
creation timeouts. Broker connections and durable task-queue declarations worked;
the critical task queue was empty, with no consumers. Observability readiness
recovered after disk cleanup. An official data-preserving virtual-host recovery
command completed, but full worker recovery was not verified. This is an open
follow-up, not evidence that background job execution passed. No application durable task
queues or message stores were deleted. Temporary diagnostic hooks were removed.
Check virtual-host/control-queue readiness and worker lifecycle before launch;
a broker process ping alone does not establish application queue readiness.

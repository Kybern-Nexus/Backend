# F-03 — pinned development Compose stack

Recorded 2026-10-20. Owner: Codex (engineering implementer).
Backend base `7fb42bcdf4615d28ef47a76742b0f3f3c21ae0e1`; frontend base
`68d64aaa0e8a1db5d7114417641f09524236e92c`. Working trees also include earlier
F-02/F-06 changes. Source hashes: `f-03-source-snapshot.json`. No push/deployment.

## Acceptance

1. Compatible exact patch/digest selections, hashed Celery 5.6.3 dependency,
   API/migration/worker/frontend builds and the full telemetry topology are present.
   PostgreSQL/Redis existing image digests and volume names are preserved. The
   worker is a minimal connected transport process, not F-04 domain execution.
2. Core/search/app/observability profiles, memory caps, persistent volumes,
   loopback-only published ports and native/aggregate readiness probes are present.
   API and worker gate startup on migration success. Anonymous Grafana/Rabbit
   administration is rejected. Generated credentials remain ignored and mode 0600.
3. Full cached-image startup measured **77.8 seconds** from stopped containers with
   preserved volumes. Docker working-set sample **1991.73 MiB** across 14 running
   containers; configured caps **5408 MiB**, including the exited migration job.
   Managed DB/Redis/broker/search URL/TLS substitutions resolved without code edits,
   but no real managed provider connection was attempted.

See [runbook](../../development/compose.md) and `f-03-resources.json` for settings,
resource observations and operational constraints.

## Executed verification

- `docker compose --env-file .env.compose -f compose.dev.yaml --profile app --profile search --profile observability config --quiet`: passed.
- Parse normalized Compose JSON; assert all published host addresses are loopback,
  sum memory caps below 6 GiB and managed endpoint overrides resolve: passed.
- `uv pip compile` both runtime/dev input locks with `--python .venv/bin/python --generate-hashes --no-emit-index-url`, then `uv pip sync --require-hashes`: passed with writable `/tmp/martsplaza-uv-cache`. Existing lock selections retained where compatible; Celery and dependencies added.
- `BUILDX_CONFIG=/tmp/martsplaza-buildx docker compose --env-file .env.compose -f compose.dev.yaml -f compose.cloud.yaml --profile app build api`: passed after storage recovery.
- Equivalent `build frontend`: passed after adding certificate secret to both npm install and Next's build-time font fetch. Production standalone/static/public runtime output included.
- Full `up -d --no-build --wait --wait-timeout 240` with app/search/observability and the ignored local VFS override: passed; elapsed 77.8 s. Image downloads/builds excluded.
- Migration job exited successfully; `docker exec backend-postgres psql -U backend -d backend -Atc 'SELECT version_num FROM alembic_version'`: `b91e2a7c604d`.
- `.venv/bin/python scripts/run_verification.py --integration`: **46 passed**, no skips; includes new Compose resource/isolation/pin tests and credential initialization no-overwrite/permissions test.
- `.venv/bin/python ops/verify_dev_stack.py`: passed API/OpenAPI, production frontend and Grafana health; unauthenticated admin rejection; unique synthetic Elasticsearch index create/write/read/delete; OTLP synthetic trace/log/metric acceptance and Collector→Tempo trace retrieval.
- `docker inspect` selected running development containers: all running, none with OOMKilled state at the check. Aggregate observability readiness healthy.
- Ruff F401/F821 checks for new ops, worker, initialization and Compose test sources: passed. `git diff --check` both repos: passed.
- `scripts/init_compose.py`: preserved existing credential file. `ops/repack_vfs_image.py collector`: dry run passed; guarded execute helper not separately rerun after equivalent ad-hoc repacking operations.
- `uv pip check --python .venv/bin/python`: passed after lock installation.
- Implementation tracker regenerate/check: passed after evidence attachment.

## Failures resolved and limitations

The host has 8 GiB cgroup memory and a 32 GiB filesystem with Docker VFS. Image
layer duplication exhausted disk during initial startup/build, causing package
signature-verification errors, service file-write failures and Elasticsearch disk
watermark warnings. We did not bypass signatures, TLS or disk safety checks.
Stopped/removed only new development containers while preserving all data volumes,
reclaimed this session's unused build cache, and repacked selected local images.
The full disk temporarily prevented sandbox setup itself; recovery container
cleanup needed an escalated command. No database/Redis volume was deleted.

Elasticsearch, Grafana and RabbitMQ used locally repacked derivatives in the startup
measurement. Collector was repacked afterward as a storage-only cleanup; endpoint
and synthetic telemetry verification passed again afterward. The tracked Compose
file still selects upstream pins; ignored `compose.vfs.yaml` selects local variants.
These derivatives have different image identities, may contain development runtime
filesystem changes, and must not be published as upstream/production artifacts.
See runbook/helper for fresh-machine options and local repacking safeguards.

Disk ended around 26/32 GiB used with roughly 3.9 GiB available. Prefer additional
disk or fewer active profiles for future builds. Source image pulls on a fresh VFS
workspace still need substantial extra space; this is not a claim that the normal
full build fits any 32 GiB VFS host without maintenance.

The full workspace memory sample was about **7.79 GiB**, including significant
reclaimable filesystem cache, despite the much smaller Docker working-set sum.
This is an idle/synthetic snapshot, not load/peak capacity or an OOM-free guarantee.
Bounds/profile switching are development budgets; R-02 still validates workload
capacity and failure behavior. See structured sample for individual containers.

Restrictive umask created unreadable nonsecret configs; chmod 0644 fixed service
access. Internal gRPC/HTTP initially entered the inherited egress proxy; preserving
NO_PROXY and adding explicit Compose names/loopback fixed internal routing. Grafana's
local wget probe needed `-Y off` for loopback. External optional Grafana plugin-key
fetches may need runtime CA configuration; built-in datasource readiness works.

Backend image's worker source was subsequently formatted by Ruff; the semantic
worker bootstrap is unchanged. No domain outbox, DLQ/retry guarantees, application
OTel instrumentation, complete dashboards, external alert delivery, hosted-provider
validation, image vulnerability clearance or production deployment is claimed.
F-04 durable execution is next; F-05 instrumentation follows it. Launch gates remain
pending and security/supply-chain findings remain open.

# MartsPlaza deployment reference

The integration deployment is defined by [compose.integration.yaml](compose.integration.yaml)
and the [integration deployment runbook](docs/operations/integration-deployment.md).
Use those files for actual commands, resource limits, environment settings and
service health checks. This document does not authorize an infrastructure migration.

## Current services

- FastAPI serves the API. Separate Celery workers consume critical, dialogue,
  notification and search work; the dispatcher and indexer run independently.
- PostgreSQL remains the transactional authority for identity, inventory, orders,
  financial records, outbox events and deadlines.
- Redis supports configured ephemeral coordination and rate limiting. RabbitMQ
  transports durable worker messages; PostgreSQL execution records preserve
  recovery and deduplication authority.
- Elasticsearch supplies search projections. The integration Compose file runs
  its Elasticsearch service; it does not replace it with another search engine.
- Media storage and delivery use the configured local/S3-compatible provider
  boundary. Transactional email and telemetry use their configured integrations.
- Frontend and admin applications have separate build/deployment configurations.
  Their hosting/runtime compatibility must be verified in their own repositories.

## Release and operation

The backend workflow builds and scans a candidate in parallel with verification.
Publication waits for every verification, dependency audit, secret scan and image
check. Deployment uses the exact published digest and waits for service health;
it does not select an unverified mutable tag. See
[CI performance and publication gates](docs/operations/ci-performance.md).

Keep credentials in deployment secrets/environment files, outside Git. Preserve
existing host-port overrides. Validate database connection capacity and worker
queue assignments before increasing processes. Operational references:

- [Deployment and rollback procedures](ops/deploy/README.md)
- [Database connection capacity](docs/operations/database-capacity.md)
- [Database backup and restore rehearsals](docs/operations/database-recovery.md)
- [Worker queue ownership and rollout](docs/operations/worker-queues.md)

A healthy container or managed database does not establish high availability,
restore readiness or absence of data loss. Availability, recovery times,
throughput and user latency require current deployment measurements and drills.

## Cost planning

There is no validated monthly quote in this repository. Before choosing a hosting
plan, price the configured compute roles, database capacity/backups, Redis,
RabbitMQ, Elasticsearch, media storage/requests/egress, telemetry retention,
transactional email and network charges for the intended region and workload.
Include redundancy, restore storage, support and tax assumptions. Provider quotes
and load/recovery evidence should accompany any proposed deployment change;
resource consolidation or a provider substitution needs its own reviewed rollout.

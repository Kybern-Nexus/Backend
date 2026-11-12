# PostgreSQL connection capacity

Every application process owns a lazy SQLAlchemy pool. Configure these settings
through environment variables; Compose forwards their `MP_` equivalents to API,
worker, publisher and one-off application services. Existing host ports are
unchanged. A restart/recreation is needed for changed settings to take effect.

| Application setting | Compose setting | Default | Meaning |
| --- | --- | --- | --- |
| `DB_POOL_SIZE` | `MP_DB_POOL_SIZE` | 5 | Maximum retained connections per process; allocated lazily |
| `DB_POOL_MAX_OVERFLOW` | `MP_DB_POOL_MAX_OVERFLOW` | 10 | Additional temporary connections; zero disables overflow |
| `DB_POOL_TIMEOUT_SECONDS` | `MP_DB_POOL_TIMEOUT_SECONDS` | 5 | Maximum wait for an available pool connection |
| `DB_POOL_RECYCLE_SECONDS` | `MP_DB_POOL_RECYCLE_SECONDS` | 1800 | Replace aged connections on their next checkout |

Pre-ping checks a connection before reuse. A stale idle connection can be
replaced; an interrupted transaction still fails and must use the workflow's
existing idempotent recovery. Recycling does not interrupt a checked-out
transaction or impose a statement timeout. `DB_CONNECT_TIMEOUT` separately
bounds a new connection attempt. Checkout timeout plus connection/ping time is
not a complete HTTP deadline. Increasing pool sizes is not a substitute for
investigating long transactions, database locks or slow queries.

## Budget before increasing replicas

Use the actual deployed process topology, including prefork worker children:

```
application_connection_ceiling = sum(process_count * (pool_size + max_overflow))
required_database_capacity = application_connection_ceiling
                           + migrations/administration/monitoring connections
                           + emergency headroom
```

Count each API worker in every replica, each Celery child that opens a database
connection, and each dispatcher/publisher process. Publication lanes are threads
sharing one process pool, rather than five independent pools. Include temporary
old and new replicas during rolling deployments. An idle process may use no
connections, but a capacity plan must allow for its configured ceiling.

For example, two API replicas with two processes each, four solo Celery workers
and one dispatcher are nine pools: defaults allow **135** application connections
before operational headroom. That does not fit a server allowing 100 connections.
Using size 5 and overflow 0 for that topology allows 45; whether it meets latency
and throughput needs must be measured. These are arithmetic examples, not a
production sizing recommendation or a claim about the current deployment.

Set a database budget first, reserve access for operations, then distribute the
remaining capacity among process pools. Per-service overrides can be supplied
in production deployment configuration when lanes have different needs. Avoid
forking with an already-used engine/checked-out connection; Celery workers should
open their own connections after start. If introducing PgBouncer or another
proxy, validate transaction/session semantics and TLS separately.

## Exhaustion and recovery checks

`verification/test_database_pool.py` creates its own tiny pool against loopback
`backend_verify`. It holds both its base and overflow connections, verifies a
third checkout times out, then verifies successful reuse and overflow release.
A second scenario terminates only that test pool's owned idle backend and checks
pre-ping replacement. A third scenario checks rollback/return after a query
error. No arbitrary sessions or service containers are terminated.

Run with the normal isolated integration/broker verification runner, sequentially
with other database suites. Never point these tests at a shared application or
production database. The fixture disposes its own pool. SQLAlchemy failures keep
the existing sanitized private 503 response; pool diagnostics and credentials
must not be exposed to browsers.

Production acceptance still needs an agreed workload/SLO, measured connection
peaks, database CPU/I/O/lock observations, rolling-deployment headroom and managed
provider limits. This local check does not certify production capacity.

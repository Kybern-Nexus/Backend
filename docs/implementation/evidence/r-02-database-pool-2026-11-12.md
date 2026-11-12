# R-02 PostgreSQL pool boundaries — 2026-11-12

The shared application engine previously relied on implicit SQLAlchemy pool
limits. It now reads validated per-process size, overflow, checkout-wait and
recycle settings. Environment templates and Compose forward the same settings
to application services without changing host ports. Defaults retain size 5 and
overflow 10, reduce pool checkout wait from SQLAlchemy's implicit 30 seconds to
5 seconds, enable stale-connection pre-ping and recycle connections older than
1800 seconds at checkout. New connection establishment still uses the existing
separate `DB_CONNECT_TIMEOUT` setting. No schema migration is needed.

The verification creates a separate size-1/overflow-1 pool on loopback
`backend_verify`. Two owned connections exhaust it; a third times out at the
configured 200ms wait. Both connections are returned, overflow is closed and
subsequent queries succeed. Other scenarios terminate only that pool's owned
idle backend and verify replacement, and verify rollback/connection return after
a database query error. Invalid settings are rejected with field-specific
validation errors. No production sessions, containers or provider accounts are
changed.

See `docs/operations/database-capacity.md` for the replica/process connection
budget, rolling-deployment headroom and production acceptance boundaries.
Increasing pool size does not fix lock contention or guarantee request latency.
Pre-ping does not retry an interrupted transaction. Local pool tests do not
certify production throughput or complete R-02/R-01/DEC-07 acceptance.

Validation:

- Full local backend/broker suite: **1,364 passed in 597.93s**.
- Final focused pool/settings checks: **40 passed in 2.29s**.
- Compose configuration valid; all host ports identical to the previous revision;
  pool settings reach all eight database-using services, including inherited
  worker environments.
- Changed engine/new test Ruff and formatting, source hashes, tracker,
  release-coverage and whitespace checks passed.

The adjacent source snapshot hashes the exact runtime configuration, engine,
Compose/templates and final pool tests. R-02 remains in progress.

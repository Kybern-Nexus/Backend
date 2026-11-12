# Independent worker queues

The outbox publisher routes the existing ID-only `martsplaza.execute` task using its persisted event type. Database authority, locks, inbox deduplication, retry deadlines and external-effect fences are unchanged. Workers do not infer permissions from the queue name.

| Lane | Default queue | Events | Compose service |
| --- | --- | --- | --- |
| Critical | `martsplaza.tasks.v1` | Financial work, fulfilment/dispute deadlines, handback/control and unknown event types | `worker` |
| Dialogue | `martsplaza.tasks.v1.dialogue` | `dialogue.*`, including Marts model execution/recovery | `worker-dialogue` |
| Notifications | `martsplaza.tasks.v1.notifications` | `notifications.*`, `commerce.receipt.remind_*` | `worker-notifications` |
| Search | `martsplaza.tasks.v1.search` | `catalog.project` | `worker-search` |

The indexing loop remains its existing separate `indexer` service. Native task rejection and durable application dead-letter records retain the shared configured dead-letter queue. Unknown events still reach the critical worker's existing handler allowlist/dead-letter path.

## Configuration

`TASK_QUEUE` defines the critical/base name. `DIALOGUE_QUEUE_SUFFIX`, `NOTIFICATION_QUEUE_SUFFIX` and `SEARCH_QUEUE_SUFFIX` define the three suffixes; names are base plus dot plus suffix. Compose exposes the corresponding `MP_` variables, consistently for API, dispatcher, indexer and every worker. Defaults are in the example environment files. Queue names must be distinct from each other and the dead-letter queue, with a maximum of 255 UTF-8 bytes. Suffixes use lowercase letters, digits, underscores or hyphens.

Each worker command must subscribe only to its own lane using `--queues=<queue>`. The Celery application declares all task queues so they can be selected explicitly; starting a worker without an explicit subscription consumes all lanes and defeats capacity isolation. Tests intentionally use that mode for ordinary fixtures, and explicit lane subscriptions for the isolation drill.

Compose uses separate solo worker processes at concurrency 1, with prefetch 1 and late acknowledgement. Each lane can later receive its own replicas/concurrency and managed runtime allocation. Provider and production connection settings stay in configuration; no provider-specific routing is introduced.

For local startup, use the existing initialized `.env.compose` and enable the required dependency profiles, for example:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml --profile '*' config --quiet
docker compose --env-file .env.compose -f compose.dev.yaml --profile '*' up -d --build
```

Existing port mappings and persistent volumes are preserved. Each worker has a distinct role/hostname and a health check that pings that worker specifically.

## Rollout and draining

Start the updated lane consumers before updating producers. Keep the critical/base consumer running: messages already published by the earlier version remain there, and the existing task/handler contract can still process them. New publishers route subsequent deliveries to their lanes. Do not delete/recreate the original queue, rewrite event IDs or manually mark records complete. A durable outbox redelivery may cross the old/new queue boundary; existing transactional inbox deduplication still prevents repeated committed handlers.

Before removing a legacy consumer, check ready and unacknowledged counts, the durable outbox, receipts, retry/deadline state and dead letters. Likewise, changing a configured suffix requires draining or explicitly consuming the previous queue. Coordinate the same configuration across publishers and workers. Roll back consumers/producers together while retaining pending queues and the database recovery mechanism.

## What isolation does and does not guarantee

The real RabbitMQ test holds the notification worker on an owned PostgreSQL row lock, then starts a critical-only worker and publishes a critical health event. That event must complete while the notification worker is still blocked. Releasing the lock must let the notification event complete too. No live email or model call is made.

This provides separate execution capacity for slow job classes. It does not reserve PostgreSQL connections, RabbitMQ throughput or outbox publisher slots. The dispatcher now runs an independent bounded publisher loop per lane; sustained saturation and large-data query costs still need separate measurement. Financial provider I/O remains in the critical lane under its existing bounded/fenced protocol. Agreed SLOs, managed broker failover and production sizing remain open.


## Independent outbox publication

The dispatcher also isolates publication: one thread per fixed lane selects only that lane's due pending/published records. There are four task-publication lanes plus an independent `dead_letter` publication loop for `system.dead_letter`; it targets the existing dead-letter queue directly and needs no additional worker service. This prevents a dead-letter backlog from taking critical publication slots. `OUTBOX_LANE_BATCH_SIZE` defaults to 25 (1–250), exposed in Compose as `MP_OUTBOX_LANE_BATCH_SIZE`. `OUTBOX_POLL_SECONDS` remains the interval between batches for each lane. `OUTBOX_BATCH_SIZE` still bounds deadline promotion; it no longer defines a single shared publication batch in the dispatcher.

Each lane proceeds independently into its next batch, so a slow notification confirm does not make critical publication wait for another lane's batch to finish. SQL selection and broker routing share the same event classification rules, including escaped literal underscores in prefix matching. Within a lane, selection retains `available_at`, event-ID ordering and `SKIP LOCKED`; concurrent dispatchers may still deliver out of order, and domain commands retain their existing authority/version checks. Direct internal `publish_due` calls without a lane retain their previous all-lane behaviour; production dispatcher loops always select a lane explicitly.

Each attempt uses its own SQLAlchemy session/transaction and broker connection. No session or connection is shared between threads. Confirmation/commit crash semantics, retry backoff, dead-letter handling and inbox deduplication are unchanged. Threads stop between attempts and receive a bounded shared 20-second shutdown grace. Compose allows 45 seconds for dispatcher shutdown by default (`MP_DISPATCHER_STOP_GRACE_PERIOD`); interruption after broker acceptance still requires the existing durable redelivery/deduplication protocol.

The dispatcher health command requires fresh maintenance and all five publisher heartbeat files. It can therefore detect a stale lane even when others continue. Heartbeats indicate loop progress, not successful broker delivery; backlog/error signals remain necessary. Existing metrics currently aggregate the outbox, so per-lane backlog/oldest-age observability remains follow-up work. Shared PostgreSQL/RabbitMQ limits and broad workload/SLO qualification are not removed by thread isolation.

## Lane observability

The dispatcher collects one bounded aggregate snapshot using the same lane classification as SQL publication and broker routing. `OUTBOX_METRICS_QUERY_TIMEOUT_MS` defaults to 1000 ms (10–10000), with Compose override `MP_OUTBOX_METRICS_QUERY_TIMEOUT_MS`. The timeout is transaction-local and is reset when the read session returns to its pool. The existing telemetry interval controls collection frequency.

| Metric | Meaning |
| --- | --- |
| `martsplaza_outbox_lane_records{lane,outcome}` | Pending, published and dead outbox records, with five fixed lanes and three fixed statuses |
| `martsplaza_outbox_lane_oldest_due_seconds{lane}` | Oldest eligible pending/published record; future work/retries and dead records do not contribute |
| `martsplaza_outbox_collection_ok` | Last collection succeeded (1) or failed (0); absent before the first attempt |
| `martsplaza_outbox_last_success_seconds` | Timestamp of the last successful snapshot |
| `martsplaza_outbox_collection_age_seconds` | SDK-observed time since success |
| `martsplaza_outbox_collection_interval_seconds` | Configured telemetry collection interval |

Counts remain last-known on collection failure; they are not replaced with zero. No lane data or success timestamp is fabricated when no collection has succeeded. Errors log only the exception class, never SQL/provider exception bodies. Existing aggregate outbox metrics remain compatible and derive from the same snapshot.

The **MartsPlaza outbox lanes** Grafana dashboard uses maxima across dispatcher replicas for counts, avoiding double-counting the same shared outbox. Inspect collection health and age before treating displayed counts as current. These are database outbox observations, not RabbitMQ ready/unacknowledged counts or external-effect completion metrics; retain the Marts/notification/financial workflow dashboards too.

New lane-delay alerts require all reported collectors to be healthy and fresh. Diagnostics alerts distinguish query failure from stale observations. Freshness uses `time() - last_success`, so a cached, frozen metric cannot appear fresh merely because its previously reported age was small. The stale window is three configured collection intervals, with a 60-second minimum; the lane overdue warning uses the existing local 60-second/2-minute engineering baseline, not an agreed production SLO. Aggregation is conservative across reporting dispatchers. Legacy aggregate alerts remain for compatibility.

SDK callbacks emit only fixed lane/status labels; collector privacy processing independently removes other keys and non-enumerated lane values. No event, buyer, store, email, price, bank or custom queue-name label is exported.

To validate the actual privacy/export path locally, with the development collector running:

```sh
.venv/bin/python scripts/verify_outbox_collector.py --output /tmp/martsplaza-collector-proof.json
```

This reuses only the existing collector's cached image, creates a temporary metrics-only container with ephemeral loopback ports, sends synthetic OTLP points, checks its Prometheus output, then removes it. It never uses a live provider or scrapes user records. Use `--collector-container` if your local container name differs. Source configs/rules/dashboard updates must still be deployed/reloaded before their behaviour is live; validation alone does not update managed infrastructure.

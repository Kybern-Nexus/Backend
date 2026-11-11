# R-02 local queue backlog and worker crash recovery

This extends the local engineering baseline. It does not certify managed RabbitMQ failover, broker saturation, sustained arrival rates, production queue isolation or launch readiness.

## Scope

`verification/test_broker_delivery.py` uses real RabbitMQ publisher confirms, durable queues, PostgreSQL outbox/inbox records and separately launched Celery workers using the solo pool at concurrency 1. Production pool/process configurations need their own qualification. Each run selects a dedicated `martsplaza_verify` vhost and uniquely named verification task/dead-letter queues. Teardown terminates only owned worker processes, deletes their queues and removes synthetic event/receipt records. It never stops shared RabbitMQ or production workers.

Two added scenarios cover:

1. **Offline backlog and duplicate burst:** publish 64 synthetic health events with no consumer, assert 64 messages actually queued, start a worker and require every event to complete. Publish the 64 IDs again, followed by a FIFO marker. After the marker completes, require exactly 64 inbox receipts and one handler execution per logical event. This is bounded backlog recovery, not a throughput benchmark or an exactly-once delivery promise.
2. **In-flight worker crash:** hold the synthetic event row lock, publish it, and observe PostgreSQL reporting a consumer blocked by that exact lock holder. Kill the owned worker while its task is unacknowledged, release the lock, start a replacement worker, and require completion with one receipt and one committed handler execution. This proves recovery from an actively held delivery rather than an idle restart. It does not simulate a crash after an external financial side effect.

Existing cases cover confirmed delivery while workers are offline, confirmed publication with an interrupted database commit, duplicate delivery, unknown handlers and malformed-task dead-letter routing. Provider financial idempotency and managed failover require separate evidence.

## Reproduce

With local Compose dependencies and `.env.compose` initialized, run from Backend:

```sh
.venv/bin/python scripts/run_local_broker_verification.py
```

The helper reads the local broker credential without printing it, prepares only the verification vhost permissions, and invokes the complete isolated verification suite with broker tests enabled. Do not run another database verification suite concurrently. Docker must target the local daemon. The helper currently expects the development RabbitMQ container name `backend-rabbitmq-1`.

The tests inspect aggregate queue counts and synthetic job outcomes. No model, payment, delivery or real customer credentials are used. The notification broker checks additionally use local Mailpit.

## Remaining work

Measure backlog age, throughput, retry pressure and fairness under an agreed sustained workload; test independent queue/pool capacity and managed broker failure/reconnection. Qualify real provider side-effect recovery separately. R-02 and its R-01 prerequisite remain open.

## Result

The complete isolated Backend verification suite with broker checks enabled passed: **1,254 tests in 383.78 seconds (6 minutes 23 seconds)**. This includes all six broker delivery scenarios, real notification broker checks, and the earlier authentication event-loop regression. The process exited successfully. The exact command was `.venv/bin/python scripts/run_local_broker_verification.py`. Source snapshot: `r-02-broker-source-2026-11-11.json`, based on Backend `4e0ac73`. Import-order, source-hash, tracker, coverage-map and whitespace checks also passed. This run does not include production infrastructure or frontend browser acceptance.

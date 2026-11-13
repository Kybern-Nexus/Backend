# R-03 development worker recovery — 13 November 2026

Evidence E-R03-011 resolves the local worker follow-up from E-R03-010. The
existing development worker now answers its control ping and has an active
critical-queue consumer. This is local operational acceptance, not independent
security or managed-production failover acceptance.

## Observations and recovery

The worker had been restarting following RabbitMQ pidbox/control-queue creation
timeouts. Broker process ping, TCP/AMQP connection and durable task-queue
creation worked; those checks had not established temporary control-queue
readiness. The critical application queue was empty. An earlier virtual-host
recovery had not established full worker readiness.

After confirming capacity was available, the existing local RabbitMQ node was
gracefully restarted with its persistent volume intact. Worker protocol
readiness then passed. No application queue, message store or volume was
removed, and no configuration, credentials, ports or application code changed.
The timing supports a broker operational recovery after the earlier disk
pressure; it does not establish a particular corrupted file or exclusive cause.

## Verification

- Existing development worker: targeted Celery control ping returned pong;
  passive queue declaration found one critical consumer. The temporary
  sitecustomize diagnostic hook was confirmed absent.
- Worker remained healthy for a further 174.9-second observation window, with
  unchanged process start and restart count. The development stack's configured
  health checks were passing at the final observation, including the aggregate
  observability readiness check.
- Existing real broker regression: **13 passed in 51.08s**, no skips. Dedicated
  martsplaza_verify vhost, backend_verify PostgreSQL database, Redis DB15 and
  unique verify.* queues were used; fixture workers/records/queues were cleaned
  up. No live model, email, payment or delivery provider was used.
- Regression covers confirmed offline publication, worker restart and inflight
  redelivery, duplicate receipt fencing, confirmed-but-unrecorded publication,
  native/durable dead-letter handling, backlog drain, and isolation/routing of
  the four lanes plus independent publisher progress under slow confirms.
- Tracker/coverage, documentation whitespace, exact relevant source hashes and
  redacted complete-history secret checks are validated before publication.

The isolated source workers exercise current application logic; this does not
claim the full background-job suite ran inside the newly hardened runtime image.
E-R03-010 records the separate native/container/API/browser image checks. No new
runtime build or broad application regression was necessary for this
operational/documentation-only change.

## Remaining R-03 work

Continue action/build-tool lifecycle and provider-boundary review, hosted complete
image build/push/deploy and arm64 acceptance, repository/CD protections, retained
GitHub history cleanup and credential revocation, and independent assessment
under R-01/DEC-07. Keep build workers separate from stateful services and retain
capacity reserves. No launch gate is marked passed by this recovery.

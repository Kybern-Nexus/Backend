# Commission polling when a webhook is missing

18 November 2026 — fixed Payluk item 3, staging implementation.

The reconciliation sweep can enroll already recorded commission receipts for
scheduled read-only monitoring. Each durable poll is bound to the original
merchant, provider receipt, paid attempt, sealed commercial context and encrypted
source observation. Unbound resources and review-only receipts are not enrolled.
The private transaction reference is recovered from authenticated source evidence;
it is never supplied by a browser or stored in a queue payload.

A `payluk.commission.poll` delivery uses the existing outbox/inbox and post-consume
worker phase. A committed local claim and expiring lease precede one merchant
transaction GET. Every read uses the same distributed Payluk account budget as
capture, verification and other requests. Budget deferral makes no request and
does not renew freshness. Concurrent/replayed deliveries cannot duplicate the
active read. Expired leases permit safe GET recovery after a crash; collection
accounting remains independently idempotent.

Original context, source proof and current claim/event identity are rechecked
before applying a response. A successful exact receipt refreshes the persisted
check deadline without creating another commission collection. The latest
response, its digest and observed timestamp are retained with context-bound
authenticated encryption. Archive failure rolls back the refresh. Provider
errors retry with bounded backoff/attempts, without storing exception bodies.
Adverse or changed evidence is retained for financial review; known money is
never silently erased or treated as a bank receipt.

## Freshness is a financial fence

Payout requests/pre-submission checks and voluntary refund calculations pause when
an enrolled poll is in review, overdue, outside its monitoring window or missing
required snapshot proof. These reads use persisted deadlines and do not depend on
provider credentials or the polling enable flag. Disabling integration cannot
make an existing overdue receipt current. A healthy read can restore expired
freshness; it cannot clear existing financial-review holds. Exhausted reads,
dead job delivery, changed credentials/source context and elapsed monitoring
windows enter review. Window expiry never establishes provider finality.

## Configuration

All configuration is server-only and shared by development Compose services.
Existing staging reconciliation/application prerequisites remain required.

| Setting | Default |
| --- | --- |
| `PAYLUK_STAGING_COMMISSION_POLL_ENABLED` | `false` |
| `PAYLUK_COMMISSION_POLL_INTERVAL_SECONDS` | `900` (15 minutes) |
| `PAYLUK_COMMISSION_POLL_MAX_STALENESS_SECONDS` | `3600` (1 hour) |
| `PAYLUK_COMMISSION_POLL_WINDOW_SECONDS` | `2592000` (30 days) |

Compose uses the corresponding `MP_` variables. Freshness must cover the interval
and read timeout. The existing verification lease, timeout, request spacing and
maximum read attempts are reused. Test isolation explicitly disables monitoring
and resets its defaults rather than inheriting developer credentials/settings.
No development ports are changed. Apply migration `c03q20261118q` before starting
the updated workers/API.

These defaults are staging operational bounds, not provider-approved settlement
finality or a capacity guarantee. The shared budget can defer checks; overdue
checks remain held rather than being assumed successful. Actual production
volume, quotas, monitoring horizon and financial finality require partner
acceptance under fixed item 4.

This completes the local missing-webhook GET/scheduling/recovery path for already
bound commission receipts. It does not discover or initiate new commission
collection, set Payluk's dashboard commission, release seller funds, approve KYC
or execute withdrawals. Those remaining item 3 integrations and the real
provider-backed lifecycle remain gated; production execution is rejected.

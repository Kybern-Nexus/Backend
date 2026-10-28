# T-03 durable dispatch and guarded item release

Local implementation, 2026-10-27. No live adapter, authoritative dispute source or
public withdrawal/release activation is supplied by this slice.

## Payout dispatch

An internal payout reservation atomically enqueues `commerce.payout.execute` with
only the payout reference. The existing PostgreSQL outbox, RabbitMQ/Celery consumer
and inbox receipts accept that work. The database-only handler creates the owned
operational dispatch row; provider I/O runs after consumer commit.

Before any external call, dispatch persists a lease, attempt counter and a watchdog
recovery deadline. A worker crash after the financial submission fence is therefore
recoverable through `commerce.payout.recover`. Redelivery consults the existing
payout state and never submits an uncertain operation again. Concurrent deliveries
respect the operational lease; the financial submission fence remains authoritative
even if a worker outlives its lease. Stale workers cannot overwrite a newer lease.

Unknown/pending outcomes schedule bounded lookup recovery. Provider failures with
unconfirmed returns also use lookup, while local pre-submission failures retry
only safe internal restoration. Exhaustion or financial conflict moves dispatch
to `needs_review`; it never fabricates failure, refunds or available funds.

The default adapter registry is empty. Unconfigured work becomes `waiting_provider`
without claiming financial submission or calling an SDK. Trusted startup/operator
wiring can use bounded `resume_waiting` batches after the corresponding accepted
adapter is installed. No environment flag/browser field installs an adapter or
activates the public payout POST. Private history includes execution status.

Operational defaults are configurable server settings:

| Setting | Default | Purpose |
| --- | --- | --- |
| `PAYOUT_EXECUTION_LEASE_SECONDS` | 120 | Watchdog/lease interval |
| `PAYOUT_LOOKUP_DELAY_SECONDS` | 60 | Delay before the next lookup |
| `PAYOUT_LOOKUP_MAX_ATTEMPTS` | 12 | Bounded execution/lookup budget before review |

The accepted provider's actual protocol/SLA must determine launch values. A missing
lookup result is never permission to repeat a bank submission.

## Release coverage contract

`CoverageSource.read` is a trusted **database-only** receipt/dispute/refund adapter,
called under the order lock. Its snapshot binds item, store, version, observation
time, confirmed releasable quantity and deadline releasable quantity. It must have
complete authoritative coverage and change version on every eligibility-affecting
receipt, dispute, refund or hold event for that item. No default source exists.
Ordinary chat, missing dispute tables or zero returned rows cannot mean no dispute.

The release assessor independently checks paid stock/ledger/recovery scope,
verified physical handover, cancellation, exact quantity bounds and existing
release history. Before three elapsed days, it caps release by satisfactorily
confirmed, currently eligible quantity. At the original handover plus three days,
it can consider the full currently eligible quantity. It does not restart time
from deployment, ETA, packing or seller dispatch. Counted goods require whole
physical base items; unknown measurement terms cannot authorize partial releases.

## Provider approval and local booking

Only a normalized internal `TrustedRelease` from an accepted financial adapter can
book a release. It binds provider, canonical event/operation, paid item, current
coverage version, cumulative quantity, exact incremental seller proceeds, NGN and
authoritative observation time. Approval must not precede its coverage/receipt or
automatic-release authority, and cannot be in the future. The local source must
still match when booking. A changed hold/coverage version fails closed.

Cumulative seller-net allocation uses rational half-up kobo, subtracting prior
cumulative releases rather than rounding each increment independently. Tiny/zero
incremental money does not duplicate a journal. The transaction records immutable
quantity/approval evidence and moves only the exact permitted held proceeds to
available. The same financial operation can receive multiple event aliases; each
alias is fingerprinted and cannot cause another transfer. Changed event/operation
facts reject. Conflicting or incomplete live evidence must be retained by the
future adapter ingress/reconciliation workflow before invoking this internal gate.

This books partner-confirmed seller proceeds, not a bank payout or custody by
MartsPlaza. It does not recognize/transfer platform commission, complete a purchase,
close a dispute, refund anything or install a provider. Fee-release authority and
full completion qualification remain separate acceptance.

## Data and verification

`t03d20261027d` adds operational dispatch leases, immutable item releases and
canonical release-event aliases. Scope/cumulative quantity/money/chronology guards
and populated rollback refusal protect evidence. Existing active internal payout
requests gain execution work without resetting their financial submission fence.
Synthetic fixture cleanup removes only its owned payout work before order removal.

Tests cover no-adapter waiting/resume, timeout/watchdog lookup, worker loss after
submission, concurrency leases, bounded review escalation, default missing coverage,
partial eligible quantity, stale versions/provider binding, receipt versus automatic
release timing, cumulative rounding, aliases and immutable evidence. Bounded trace
names are `payout.dispatch`, `release.assess` and `release.book`; no body, token,
private price or entity reference becomes a metric label.

## Remaining acceptance

T-03 is still in progress. T-04 must implement the actual complete item/quantity
coverage source, and the financial partner must supply accepted signed approvals.
Release-request/provider-call orchestration, complete external statement matching,
controlled support resolution and partner commission-release authority remain
unfinished. Default receipt review still reports its real unavailable dependencies;
public withdrawals remain disabled. User-deferred provider onboarding/sandbox
acceptance is unchanged. No local fake source/adapter is active in production.

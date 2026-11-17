# Canonical settlement-change polling

The staging dispatcher can now monitor already-verified bound seller escrows
without relying on another webhook. This is an independent read-only workflow;
it does not rotate capture evidence or create a refund receipt.

## Enable locally

After applying migration `c03g20261117g`, rebuild/restart API, worker and
dispatcher together. Keep the existing reconciliation/capture gates enabled and
set these `.env.compose` options deliberately:

```dotenv
MP_PAYLUK_STAGING_SETTLEMENT_POLL_ENABLED=true
MP_PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS=900
MP_PAYLUK_SETTLEMENT_POLL_WINDOW_SECONDS=2592000
```

The window is 30 days from monitor creation by default. These values are
configurable, not partner-approved account limits. All monitors share the
existing account-wide rate budget, lease, timeout and cooldown with other reads.
Each cycle independently reads the seller-scoped escrow, then the buyer-scoped
original payment transaction. Both are canonical GET requests.
Production still rejects the staging integration gates. This does not enable
buyer checkout, refunds, releases or withdrawals.

## Behavior and recovery

Only existing test merchant/key-scoped bindings with verified capture checkpoints
are discovered, in bounded batches. Queued work uses the existing durable
outbox/inbox. Due scheduling, request claims, expiring leases and delivery IDs
protect against concurrent workers and stale responses. A worker lost after
consumption is rediscovered after its lease; pending/published work is not
blindly duplicated and dead deliveries go to review.

The original sealed commercial context is checked before and after provider IO.
A valid `OPENED/ONGOING` escrow retains an encrypted paired seller snapshot
and schedules the buyer payment read through the shared request budget. The buyer
read must match the original capture charge ID, commercial reference, customer,
amount, currency, fee and escrow token. Only a fresh successful pair schedules
the next full monitoring interval. Stale pairs restart with the seller read;
failed/reversed or mismatched transactions enter review even if the escrow
still reports ongoing. Original capture history is never rewritten.
Healthy monitoring snapshots replace previous healthy monitoring snapshots;
this is not a full provider event archive. Review snapshots are retained and
not overwritten by automatic retries.

Refunded, split, disputed, investigating, completed/claimed, contradictory or
mismatched escrow evidence opens the existing assigned financial review case.
Missing canonical evidence after bounded provider failures and expired monitoring
windows also require review. Review stops automatic polling; current-session MFA,
assignment, `finance.reconcile` and self-dealing controls apply to staff access.
Read-failure evidence is labeled monitoring evidence, not verified settlement.
Known poll review also blocks capture application and maintenance re-verification.

A local review hold is not a remote freeze. Paid receipts, stock, fulfilment and
ledger entries are never silently undone. No monitor proves a bank refund,
releases a seller's money or moves funds. A staff evidence attachment is not a
financial resolution and cannot resume a held monitor automatically.

## Upgrade and acceptance

Apply migration `c03h20261117h` with matching API, worker and dispatcher builds.
Existing escrow-only monitoring evidence and review holds remain valid. New
payment snapshots bind their phase into encryption associated data; payment
monitoring evidence cannot be discarded by downgrading the schema. The existing
enablement flag and intervals now cover the complete two-read cycle.

Combined automated acceptance covers both customer scopes, charge substitution,
reversal with an unchanged escrow, amount/currency/reference/customer changes,
stale/tampered pairs, duplicates, worker recovery, bounded failures, shared budget
and downgrade protection. These synthetic provider tests do not replace the
actual provider-backed lifecycle acceptance in checklist item 5.

## Other checklist items

Settlement observations do not establish bank credit or authorize money movement.
Bank refund verification/execution is item 2; seller release, commission and
withdrawals are item 3; provider agreement is item 4; checkout and complete
provider-backed lifecycle testing are item 5. They remain separate and pending.

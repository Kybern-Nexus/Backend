# Payluk settlement safety — 17 November 2026

Capture application and maintenance re-verification now inspect retained,
canonically verified test-account evidence before proceeding. A matching escrow
refund, split or escrow-payment reversal requires review. An adverse event whose
later canonical read contradicts the event also blocks capture. Original escrow
IDs and payment references identify the commercial attempt; provider data cannot
adopt a different owner or create a new payment binding.

This is a read-only staging fence, not the completed refund integration. It uses
existing encrypted verification records, authenticates their associated data and
checks their content digest. Unrelated valid outcomes do not block an order.
Corrupt account-scoped evidence fails closed. There is no bypass flag and the
maintenance re-verification command cannot clear a known adverse outcome.

Canonical verification now writes indexed escrow/reference safety metadata in the
same transaction as its encrypted source. Capture checks only matching adverse
records, rather than decrypting the account's entire history. A per-attempt
1,000-record ceiling remains fail-closed; unrelated account volume no longer
exhausts it. Matching source records are still authenticated before review.

## Upgrade and historical backfill

Deploy migration `c03e20261117e` with the updated API, worker and dispatcher.
Older verified records intentionally remain unprojected after migration. Capture
and maintenance re-verification stop while this account has unprojected verified
history. No encryption keys are needed by the schema migration itself.

From the Backend directory, run one batch using the configured test-account
keys, repeating until `projected` is zero:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml exec -T api venv/bin/python < scripts/backfill_payluk_settlements.py
```

Each invocation authenticates and projects at most 100 records in one local
transaction, makes no provider requests and emits counts only. Concurrent runs
skip locked records; a zero result during another run is not proof that its
transaction committed. Capture independently checks remaining history. Corrupt
records stop and roll back that batch; investigate them privately without
removing the history or overriding the gate. Updated writers project new records
automatically. Old worker versions must not remain running after the upgrade.

Indexes and safety metadata can be recreated from the retained encrypted source.
Schema rollback retains that source; the previous application version restores
its conservative full-account scan and ceiling.

The guard sees evidence committed before its query. It does not make provider
changes atomic with local capture, reverse already-applied captures, detect a
missing webhook, or supply ongoing settlement monitoring. Those remain required
before buyer payments are enabled. Existing captured orders, inventory and ledger
entries are never silently rewritten by this fence.

## Why a provider refund is not yet a bank refund

Payluk's public [escrow lifecycle](https://docs.payluk.ng/concepts/escrow-lifecycle),
[dispute resolution](https://docs.payluk.ng/concepts/dispute-resolution) and
[webhooks](https://docs.payluk.ng/concepts/webhooks) documentation describes
refunds to a buyer's Payluk balance. Split settlement uses a held pool whose fee
basis can differ from gross merchandise payment; delivery-fee treatment is
configurable. Neither a REFUNDED status nor a reversed original transaction is
sufficient proof that the agreed amount reached the buyer's bank account.

Obtain partner confirmation of the buyer-credit transaction correlation, exact
net refund and fee amounts, delivery refunds, partial-quantity/item support,
bank-payment completion evidence, commission reversal, and custody/release rules.
Then implement canonical reconciliation and controlled recovery resolution.
No refund, release, withdrawal, transfer or payout request is issued here.

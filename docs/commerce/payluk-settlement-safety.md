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

The staging scan is bounded to 1,000 verified account records. Exceeding that
bound stops application rather than silently ignoring older adverse evidence.
Before production or sustained-volume testing, replace this scan with indexed,
attempt-scoped settlement projections and an assigned staff review workflow.
Do not delete verification history to work around the bound.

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

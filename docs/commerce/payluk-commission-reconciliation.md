# Canonical Payluk commission receipt reconciliation

18 November 2026. Part of fixed item 3; this does not complete seller settlement.

The operator reconciler performs one fresh, authenticated merchant transaction
read by an exact commission reference. It never posts a charge, transfer, escrow
release or withdrawal. The original MartsPlaza order must already have exactly
one confirmed Payluk attempt and an immutable paid ledger item. Its sealed
commercial binding, original merchant account and credential scope are checked
before and after provider I/O.

A receipt is recorded only when it matches the original payment token, canonical
merchant credit, NGN, successful status and the exact locked commission amount.
The current narrow contract requires a zero fee on the merchant commission leg;
it does not infer that the escrow's combined fee is provider-only. Commission
is never recalculated using today's rate, discount, activation or waiver. A
positive provider commission on a sale with a locked waitlist waiver is held
for review rather than adopted. Partial commission receipts require a separate
accepted contract.

A receipt's collection time must follow the provider-confirmed funding time,
not the later local bookkeeping timestamp. The exact commission evidence is
recorded through the existing guarded `CommissionCollection` contract. Replays
and simultaneous duplicate reads book once. Incidental metadata changes retain
a new evidence snapshot without duplicating the collection. Raw observations
are retained with authenticated encryption in `payluk_commission_observations`;
the observation context, digest and original attempt are bound to the ciphertext.
Observations cannot be updated; populated downgrade requires explicit archival.

A correlated unexpected amount, currency, fee, unsuccessful/reversed status or
second excess receipt retains its evidence and opens a settlement financial
hold. An already recorded collection remains historical evidence; it is not
silently deleted or reversed. Held settlement evidence prevents new voluntary
refund calculations from treating the disputed commission as a confirmed
retained charge. Such refund plans return an explicit reconciliation blocker.
This does not reduce protected seller-fault refund entitlements.

The command remains an explicit operator lookup. Verified updates for already-bound commissions now use the durable worker and local catch-up sweep; see [commission update safety](payluk-commission-updates.md). Separate [commission polling](payluk-commission-polling.md) now refreshes already-bound receipts when a webhook is absent. Automatic initial commission discovery and routing remain unimplemented. A missing webhook, unqueried reversal, aggregate wallet balance
or a successful local test cannot establish current financial finality. No
release, commission-routing or payout adapter is registered. The account-wide
commission configuration still cannot be assumed to implement per-sale waivers
and pre-promotion commission. Those partner requirements remain open.

## Operator use

Apply migrations through `c03q20261118q` and run the reconciliation worker/sweep so authenticated historical commission projections can be repaired. Use the existing test credentials,
configured merchant, encryption keyring and profile binding key. Both staging
reconciliation and staging application must be enabled; production is rejected.
No additional provider endpoint is hardcoded outside the existing transport.

```sh
.venv/bin/python scripts/reconcile_payluk_commission.py \
  --order-reference MP-EXAMPLE \
  --commission-reference CMSN-EXAMPLE
```

Use an actual public MartsPlaza order reference and the matching canonical Payluk
merchant commission reference. This command is an operator tool, not a merchant
UI that asks for internal IDs. Output contains state, amount in kobo and
`provider_write: false`; it contains no customer IDs, bank details or credentials.
Exit 0 means recorded; exit 2 means deferred or review; exit 1 means unavailable.
A deferred response includes the account budget's retry time. The command never
sleeps or retries provider writes. Invalid/cross-order references do not adopt
another customer's payment or freeze an unrelated order.

The operator command must not be run against an arbitrary sample or treated as
permission to enable buyer payments. The supported release/routing/KYC contract
and complete provider-backed lifecycle remain prerequisites.

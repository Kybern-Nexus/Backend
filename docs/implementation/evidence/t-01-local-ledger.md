# T-01 local ledger — 2026-10-26

Backend baseline `f10c1dd`, Frontend `afbed0f` unchanged. Final exact reviewed source
hashes are in `t-01-local-ledger-source-snapshot.json`. The implementation is captured by the commit containing this evidence; it is not
a deployment. Existing application images are not evidence of this source.

## Delivered

- Sealed balanced append-only journals, immutable paid item/quantity allocations,
  exact frozen money/commission/fee/tax/fulfilment facts and database scope guards.
- Atomic C-02 observation → stock/payment → cash and sale allocation, canonical
  charge deduplication, refund-before-capture and extra-charge/recovery accounting.
- Separate held/disputed/available/processing proceeds; internal authority/command
  deduplication, source balance checks, serialized order/item locks and recovery
  guards. No public release/payout mutation or real provider request.
- Exact cumulative quantity refund projections on locked item facts, preserving
  promotion/commission bases and delivery-fault policy; actual refund workflow
  and persisted cumulative approvals remain T-05.
- Bounded immutable reconciliation evidence, mismatch/missing/coverage states and
  closed-window posting barriers. Receipt diagnostics never repair journals.
- Private owned merchant proceeds API, exact decimal-string aggregates and honest
  missing historical coverage. PricePal's local ledger funding source remains
  unavailable for completed-purchase classification until fulfilment/resolution.
- Finite ledger telemetry operations; no private identifiers or financial payloads
  added to telemetry labels. Compose ports and private environment files unchanged.

See [ledger contract](../../commerce/ledger-and-reconciliation.md) for account
polarity, authority boundaries, parent-cleanup convention and operational limits.

## Evidence

- Expanded ledger/payment/PricePal/real-SDK telemetry suite: **75 passed in 11.73s**
  before the final recovery/recording-window additions.
- Final full regression including serialized order/item locking: **658 passed in
  77.84s**.
- Disposable ledger migration: fresh/empty roundtrip, balanced/sealed commit guards,
  immutable history, populated downgrade refusal, atomic rollback and deliberate
  parent cleanup **passed**.
- Previous C-02 payment migration updated to obtain the current Alembic head rather
  than assume the old head. Its guard/rollback/index/cleanup rehearsal **passed**
  with T-01 present.
- Changed runtime/new tests/scripts Ruff F and whitespace checks **passed**.
- Final Chromium browser regression: **28 passed in 3.7 minutes**, including
  real PricePal negotiation, checkout, unpaid order and optional reservation
  cancellation flows against the isolated API. Frontend runtime is unchanged;
  no new frontend production build is claimed for this backend-only work.

Only isolated `backend_verify` and disposable migration databases were used.
The uncommitted draft ledger tables in the isolated database were rebuilt after
an account-name correction; application data was not migrated or reset. No real
model, payment, banking, delivery or outbound messaging call was made.

## Deferred acceptance and next ownership

T-01 is locally **implemented**, not provider/launch verified. Acceptance 1 and 3
have local evidence. Acceptance 2's internal separated balances and comparison
are implemented, but actual signed provider statements, fees/taxes/custody and
reversal/payout capabilities remain user-deferred under DEC-01/DEC-08/DEC-12.

T-02 supplies verified fulfilment; T-03 authorizes release/payout; T-04 owns disputes;
T-05 authorizes and executes refund/return accounting. Their missing authority is
not simulated by the ledger, merchant read or PricePal history adapter. E-03 owns
the complete merchant financial UI. Existing release gates remain open.

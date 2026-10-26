# C-02 local completion — 2026-10-26

Backend base `0a91fea`, Frontend base `381eab7`, both development. Exact final
runtime/test hashes are in c-02-local-completion-source-snapshot.json. Historical
E-C02-001 describes only the earlier reservation milestone.

## Delivered

- Public merchant-configured optional agreement holds, atomic buyer acceptance,
  owned capacity through cart/checkout, no replay extension/revival, explicit
  cancellation/expiry and consumed history. Payment-only policy has no early hold.
- Trusted internal quote/observation contracts, explicit fee/tax maps, durable
  attempts/receipts/allocations/recovery, canonical charge deduplication, uncertainty
  reconciliation, atomic last-unit allocation and refund-required/manual-review
  paths. Financial attempts cannot be deleted by short unpaid retention.
- Delayed/out-of-order capture/refund/failure handling, funding-time commission
  and waiver, extra-charge recovery, no blind charge retries, no oversell.
- Separate reservation and accepted-price clocks, including a fresh payment
  attempt after hold expiry while the original agreement is still valid.
- Approved API-backed consent, accepted-deal and order states with named products,
  actual deadlines and honest payment unavailability; mobile and desktop coverage.
- Legacy mutations retired with 410; canonical initiation remains 503 with no
  charge. Database guards, bounded restart-safe sweepers and finite telemetry.

See [coordination contract](../../commerce/payment-stock-coordination.md) for
state transitions and exact activation limits. This supersedes C-01's blanket
unpaid/no-hold description: only an explicitly accepted optional policy can hold
stock; an unpaid order never creates or extends a hold by itself.

## Verification

- Final full backend/broker regression: **624 passed in 67.14s**.
- Focused final payment/order suite: **50 passed in 9.35s**.
- Final browser suite: **28 passed in 2.9 minutes**; real synthetic merchant/buyer acceptance → owned
  reservation → cart → pickup review → unpaid order → unavailable payment →
  cancellation → released stock → acceptance replay without revival.
- Production Next.js webpack build passed. Lint baseline passed with the same
  **4 existing errors and 1 warning**; full lint is not clean.
- Disposable payment/reservation migration rehearsals cover fresh/empty roundtrip,
  immutable identities/terms/history, terminal lifecycle, guarded populated
  downgrade refusal and parent cleanup. Migration head `c02c20261026c`.
- Runtime/new-test Ruff F and whitespace checks passed; the existing conversation
  test file retains its same four pre-existing Ruff findings (compared with HEAD).
  Compose ports preserved. No `.env` or
  private credential files are staged. No live AI/payment/delivery calls.

Browser screenshot inspected: `/tmp/martsplaza-c02-reserved-order.png` (ephemeral,
not required to run tests). Only isolated/disposable databases were migrated.
Existing Compose application images are restored after verification; this source
commit is not a production deployment.

## Explicit deferred acceptance

C-02 is **implemented**, not provider/launch verified. Acceptance criterion 1 and
local race/recovery criterion 3 have passing evidence. Criterion 2 (validated
provider protocol) remains pending: the owner deferred account verification and
live integration. Synthetic internal adapter receipts do not establish Payluk's
actual capabilities. Real signatures, capture/release/refund/reconciliation,
confirmed fees/taxes/custody and signed sandbox evidence are required before
activation. There is no exposed paid-success shortcut or fulfilment authority.

T-01 ledger, T-02 fulfilment and later refund/dispute/payout workflows retain their
own scope. No skipped C-02 local implementation is hidden behind those tasks.

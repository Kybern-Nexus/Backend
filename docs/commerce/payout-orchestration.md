# T-03 trusted payout reservation and execution core

Current Payluk integration update (2026-11-24): the public merchant payout flow
now requires an actual provider fee quote and explicit consent, then reserves
the complete debit and executes the staged intent once. See
[seller withdrawal fees](payluk-seller-payout-fees.md). The disabled-adapter and
503 descriptions below document the original local-only baseline. Current
Payluk launch eligibility now follows the owner-approved
[bank-only verification policy](../product/merchant-verification-launch-policy.md),
with no fabricated KYC approval. Broader provider acceptance remains separate.

Local implementation, 2026-10-27. Live withdrawals and financial release remain
disabled. This is not a claim of provider custody, bank integration or completed
T-03 acceptance. Receipt/release-review contracts remain in receipt-confirmation.md.

## Authority and exact amounts

Trusted adapters, not browser input, construct immutable `TrustedEligibility`
attestations binding merchant store, provider and an opaque beneficiary token.
No bank account number, credentials or document is stored in this core. Provider
facts explicitly include KYC, bank verification, revocation and expiry. Observations
are monotonic per store/provider. The latest fact is the current single beneficiary:
a new bank binding invalidates the old one; expired/revoked facts cannot authorize
submission. A browser flag or verified email cannot substitute for these facts.

A `TrustedPayoutQuote` binds store, provider, beneficiary, gross amount, confirmed
fee, bank net, NGN currency, provider minimum/maximum and expiry. Gross equals fee
plus positive bank net. No provider tariff, zero fee or financial eligibility is
guessed. Merchant-requested amounts use exact bounded integer kobo.

## Atomic reservations

Internal `request` checks active store ownership and takes a store-scoped database
advisory gate, sorted order locks, then item locks. Candidates come from positive
available balances for this provider. It rechecks paid stock/ledger/recovery scope
and earmarks exactly the requested gross through conserved available→processing
journals and immutable per-item allocations. Held or disputed balances are not
withdrawable. A payout can span paid items/orders; unavailable/recovery money is
excluded. Same command and frozen quote replay once; changed payloads reject.

Unknown or conflicting payout results cannot be spent again. A reconciliation
flag blocks new reservations and submission for that store. No automatic flag
clearing or public repair endpoint exists. A failed request that cannot safely
restore its earmarks remains `restoration_pending` until trusted reconciliation.

## External effects and timeout recovery

`payout_adapters.PayoutAdapter` is provider-neutral: `submit(PayoutSubmission)` and
`lookup(reference)` return normalized trusted observations. There is no active
adapter by default. Submission commits a durable `submitting` fence first, then
calls the adapter outside the database transaction. Provider mismatch stops before
claim. Process loss, timeout, empty lookup or uncertain response keeps proceeds
reserved. Subsequent execution uses lookup, never another submit. A provider's
absence/404 is not treated as proof it is safe to resend.

Exact provider/reference/beneficiary/amount/fee/net/currency and native-operation
identity are checked before accepting results. Provider event/operation gates
serialize duplicate facts across stores. Immutable receipts and conflicts retain
audit evidence. Old pending observations cannot regress terminal state; stale or
contradictory terminal observations are quarantined without inventing balances.
SDK exception bodies/tokens are not persisted. The submission DTO hides its opaque
beneficiary from `repr`; telemetry uses finite operation names without payloads.

## Failure, reversal and retained fees

A local rejection before any bank call can release its reservation. A provider
failure or reversal must explicitly confirm `returned_minor`; unknown returned
amounts never imply a full refund or a zero fee. Confirmed returns must be between
the quoted bank net and gross. A fee adjustment outside that agreed basis requires
reconciliation, not an inferred repair.

Verified success removes gross processing liability and records the actual partner
cash outflow. Verified failure restores only the confirmed return; any retained fee
is separately conserved in the cash journal. Verified reversal restores only actual
returned cash. Return/retained-fee shares use deterministic proportional whole-kobo
allocation across reserved items. Source keys prevent repeated settlement/return.
A reversal during payment recovery credits held proceeds and requires reconciliation,
not newly withdrawable funds. Failure restoration also respects recovery locks.

## Public boundary

Private cookie-owned merchant reads:

- `GET /api/v1/commerce/payouts`: paginated owned history, deliberately designed
  public `MP-P-…` references, amounts/status and pending restoration flags. Raw
  provider references/beneficiary tokens never appear here.
- `GET /api/v1/commerce/payouts/eligibility`: honest verification-unavailable state
  until an accepted adapter is configured; never a fabricated KYC badge.
- `POST /api/v1/commerce/payouts`: strict client nonce/amount and CSRF/ownership,
  then **503**, no payout initiated. Extra verification/provider fields reject.

Internal test attestations cannot activate this browser boundary. The existing
proceeds endpoint keeps `withdrawals_enabled=false`. No new UI bank form, synthetic
public funding/release route or legacy wallet shortcut is used.

## Data, validation and unfinished work

`t03b20261027b` adds immutable eligibility, payout requests, exact allocations,
receipts/conflicts, state/frozen-binding guards and payout settlement/reversal
journal kinds. `t03c20261027c` adds confirmed return amounts and retained-fee failure
journals. Populated rollback refuses; deliberate parent cleanup is unchanged.

Tests cover actual PostgreSQL concurrency, idempotency, rollback, eligibility,
fees/limits, held/disputed/recovery exclusions, multiple paid orders, one-call
submission, crash/timeout lookup, confirmed failures/returns, immutable evidence,
private cookie/CSRF reads and disabled public withdrawals. See implementation evidence.

Current acceptance dependencies: T-04 authoritative item/quantity dispute
coverage, E-04 staff authority, accepted provider SDK/signature/KYC/bank/quote and
bank/custody statement contracts, commission settlement and signed sandbox
acceptance. Provider-independent dispatch, conditional release orchestration,
non-financial case review and local observation matching are implemented. See
[the local completion matrix](t03-provider-independent-completion.md).
Provider activation remains explicitly user-deferred (DEC-01).

The subsequent [dispatch/release slice](dispatch-and-item-release.md) now wires
ID-only payout jobs, persisted watchdogs, bounded lookup recovery and an empty
adapter registry. It also supplies guarded internal item-release booking. Actual
coverage/provider activation and controlled reconciliation remain unavailable.


The `/seller/proceeds` screen and merchant dashboard now consume owned balances,
verification availability and paginated payout history. They distinguish quoted
fees/net from confirmed returned amounts and hide stale values on errors. They
never enable withdrawals or claim verification based on internal test facts.

Reservations scope aggregation to the owned store/provider, materialize a bounded
candidate set and lock only the prefix needed. See `PAYOUT_MAX_ALLOCATION_ITEMS`
and rollback behavior in the completion matrix. Reconciliation status includes
financial case holds, not only payment recovery flags.

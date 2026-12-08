# Confirmed legacy Payluk release binding recovery

2026-12-08. Supersedes the pending legacy-format investigation in the original
release-review evidence. No new identity/bank verification is involved.

## Confirmed owner evidence

Kainos Gadgets has one native cash release matching the frozen release intent's
provider, amount, quantity, operation and coverage. Retained older approvals use
that same operation; the newest verified approval uses a different operation.
The owner's second redacted check confirms all of the exact historical pattern:

- Native operation equals `payluk:release:<frozen release reference>`.
- Native event equals `payluk:release:<bound original escrow>`.
- Native operation is not a cash-credit ID; the fresh approval is.

This agrees with the pre-2026-11-24 adapter contract in commit e80e65c. Current
scoped canonical reads identify actual seller cash as `payluk:credit:<cash ID>`.
The initial recovery supported exact operation IDs, so it could not recognize this
specific historical binding. It correctly left the hold and balances unchanged.
Shea & Bloom's separately reported `resolved/booked` result remains valid.

## Correction and boundaries

The recovery now recognizes only this exact Payluk legacy operation/event pair,
using the immutable intent reference, original payment binding's escrow, same
item/provider, same coverage version, exact amount and exact cumulative quantity.
The fresh approval must use the current cash-credit format and pass all existing
scoped provider/reference/approval validation. A mere matching amount is not enough.

`a01v20261208` extends the database reconciliation insert guard with that same
narrow condition, only for `outcome=already_booked`. No history, operation ID or
ledger balance is rewritten, and no additional cash credit, release submission or
payout is made. The new immutable proof links the fresh cash-backed response to
the original native booking. Other references, escrows and genuinely different
current cash-credit operations remain held. Generic financial hold clearing
continues to require the established matching proof.

Operator output adds `legacy_operation_linked=true` on successful recognition.
Known rejection messages now map to bounded `check` codes instead of exposing
arbitrary error text, bank details or provider IDs.

## Validation and deployment

- Real PostgreSQL integration flow: fund, hand over, confirm receipt, book the
  historical native release, hold it and reconcile a fresh current-format
  approval. Original records, available balance and native release count remain
  unchanged; the intent is retired and its hold resolves.
- Wrong legacy reference, wrong escrow and a different modern cash-credit ID
  remain held. Direct SQL proof insertion for each mismatch is also rejected.
- 42 seller-preflight/release orchestration/admin migration tests passed in
  60.92 seconds; 63 provider-release/admin-recovery/guarded-release regressions
  passed in 24.32 seconds. Configured Ruff security and F821 passed.
- Migration applied successfully; the upstream-branch upgrade test now checks
  the single current Alembic head rather than a stale hardcoded head revision.

Deploy Backend with migration a01v20261208, then rerun the documented Kainos
lookup-only operator command. Expected success is `resolved`, `outcome=already_booked`
and `legacy_operation_linked=true`. That EC2 recheck is still pending: automated
fixtures do not establish that the actual account has been unblocked or paid out.

## Deployed account recovery confirmed by owner

On 2026-12-08 the owner ran the deployed Kainos command and reported:

```json
{"store":"Kainos Gadgets","status":"resolved","changed":true,"outcome":"already_booked","legacy_operation_linked":true}
```

This confirms the actual account's release hold was reconciled using the existing
legacy booking; it did not create a second ledger credit. Together with the
earlier Shea & Bloom `resolved/booked` result, both reported release holds are
resolved. This supersedes the pending EC2 recheck above. Merchant-page eligibility,
a subsequent payout request and bank receipt after these recoveries remain
unverified and must not be inferred from the reconciliation result alone.

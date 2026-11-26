# Payluk withdrawal amount and fee returns

Recorded 26 November 2026, Backend `9566557` plus this working tree. This is
scoped implementation and local acceptance within the existing fixed item 2.
It does not close item 2, advance a launch gate or claim actual bank receipt.

## Accepted contract

The owner confirmed that failed payouts reverse their fees as well as their
principal. Current official [webhook documentation](https://docs.payluk.ng/concepts/webhooks)
describes a terminal failed withdrawal as making the customer's wallet whole,
and defines reversals of previously settled transactions. The
[payment-intent contract](https://docs.payluk.ng/api-reference/payments/create-payment-intent)
charges amount plus the exact provider fee, including applicable VAT, not a
hardcoded fee. The installed Payluk skill was read with its installation note;
current endpoint documentation and the recorded owner answers control.

The company does not infer a return from a timed-out request, payout execution
acknowledgement, incoming notification or aggregate wallet balance. Original
purchase/escrow processing fees remain non-refundable; they are distinct from
returned bank withdrawal charges.

## Implemented behavior

- Seller payouts use the existing scoped canonical transaction read and require
  matching operation/reference, bank details, customer/merchant/environment scope,
  NGN currency, principal, exact quoted fee and timestamp before supplying the
  accepted full gross return to the ledger. Existing ordered observations,
  event/operation identity fences and immutable receipt history remain enforced.
- Canonical failed payouts restore the reserved principal plus fee exactly once.
  Reversals after verified success restore the same gross amount through the
  existing balanced reversal journal. Reads/replays never execute another payout.
- Buyer withdrawal failures release the full original reservation. A later
  verified reversal now has a truthful terminal `reversed` state rather than
  becoming available cash from a generic review label. Original `paid_at`, quote,
  bank and operation identity are preserved.
- Buyer canonical reads require a valid current observation time, no earlier than
  submission or preceding trusted provider evidence. Missing, stale/future,
  mismatched-bank/customer/fee evidence and reversal without verified success keep
  money reserved under review. Prior encrypted observations remain available.
- The existing buyer UI consumes the public state/message and explains that both
  the withdrawal amount and quoted fee returned to the wallet. No new frontend
  implementation, internal-ID UI or buyer action is needed for this status.
- Migration `c02a20261126a` permits the explicit reversal state and requires its
  execution/success/evidence fields. The database guards forbid rewriting the
  paid receipt or leaving an established reversal. Downgrade refuses to discard
  recorded reversals. Historical review rows are not automatically rewritten.

Example: a ₦1,000 bank withdrawal with ₦10.75 quoted fee reserves ₦1,010.75.
A canonical failure restores ₦1,010.75 to availability; a reversal of a verified
successful withdrawal does the same once. The tests preserve a buyer's original
₦9,800 refund-wallet credit rather than turning the separate ₦200 purchase-fee
shortfall into spendable money.

## Validation

Applied `alembic upgrade head` only to isolated loopback `backend_verify` with
synthetic configuration. The development/customer database was not migrated by
this task. Tests block real provider HTTP and use synthetic customer/bank data.

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_payluk_payout.py verification/test_payluk_payout_quotes.py verification/test_buyer_wallet_workflow.py verification/test_buyer_wallet_contracts.py verification/test_payouts.py verification/test_payout_execution.py verification/test_durable_payout_dispatch.py --tb=short
```

**224 passed in 100.77 seconds.** This includes gross restoration/conservation,
exactly-once seller journals and buyer balances, failed/reversed receipt binding,
submission/recovery fencing, stale/invalid buyer receipts, migration round-trip
preserving a paid withdrawal and refusal to downgrade populated reversal history.
An earlier narrower run passed 100 checks before expanding the negative and
migration coverage. No failing assertion was weakened or left outstanding.

Ruff formatting/security checks and whitespace checks passed. Tracker/dashboard
and release-coverage structural checks passed. The preceding pushed frontend
`50f4239` and Backend documentation `9566557` workflows both succeeded; those runs
are not CI/deployment evidence for these new uncommitted financial changes.

## What remains in the fixed checklist

Item 2 still owns actual any-amount seller-funded cash supplements, post-release
funding and retained collected-commission seller-fault funding. Accepted store
credit and historical paid terms must not be paid twice or silently rewritten.
Item 3 owns the revised release/notice mapping, single-escrow item isolation and
actual local waiver/commission cash effects. Item 5 still owns actual provider
failed/reversed lifecycle exercises; local acceptance is not provider-bank proof.
No provider key, flag, balance or real financial transaction was changed.

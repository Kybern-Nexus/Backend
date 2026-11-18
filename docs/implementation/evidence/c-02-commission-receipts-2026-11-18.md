# Canonical commission receipts — fixed Payluk item 3

18 November 2026. Backend base `7ce9064`. Frontend remains `06cfb44`; no UI
implementation changed in this work.

Implemented one fresh, shared-budget merchant transaction lookup, followed by
original sealed-sale revalidation and exact commission receipt accounting.
Encrypted immutable observations preserve canonical success and correlated
unexpected outcomes. Duplicate/concurrent receipts cannot duplicate collection;
incidental metadata changes preserve evidence without duplicate money. Amount,
account, currency, token, fee, time, waiver and collection-cap checks are enforced.
The payment-time guard uses provider-confirmed funding rather than delayed local
bookkeeping time. Known adverse observations open settlement review and block
new voluntary fee deductions until reconciled; historical receipts remain intact.
The operator workflow is traced without exporting parameters or response data.

Verification:

- Broad financial suite: **222 passed, 1 skipped**, covering commission, refund
  fees/contracts, buyer wallet, deadlines, credit, merchant bank setup, seller
  preflight/evidence, payouts and durable recovery. The skipped case is the
  explicitly opt-in credit browser journey; no frontend source changed.
- Final focused commission/refund-fee suite after review: **41 passed**. Includes
  a genuine waitlist activation/waiver, parallel duplicate receipt handling,
  delayed local booking, protected evidence on existing financial holds,
  reversal blocking a voluntary refund quote, encrypted proof, atomic rollback,
  budget deferral, unavailable provider and populated downgrade rejection.
- Fresh migration to `c03o20261118o` and empty downgrade to c03h/re-upgrade passed.
- Focused Ruff checks and operator command `--help` passed.

Commands:

```sh
.venv/bin/python var/private/validation/wallet_verify.py verification/test_payluk_commissions.py verification/test_refund_fee_policy.py verification/test_buyer_wallet_contracts.py verification/test_buyer_wallet_workflow.py verification/test_deadline_refund_sources.py verification/test_refund_buyer_fee.py verification/test_refund_contracts.py verification/test_store_credit.py verification/test_payluk_seller_bank.py verification/test_payluk_seller_preflight.py verification/test_payluk_seller_settlement.py verification/test_payouts.py verification/test_payout_execution.py verification/test_durable_payout_dispatch.py
.venv/bin/python var/private/validation/wallet_verify.py verification/test_payluk_commissions.py verification/test_refund_fee_policy.py
```

The ignored runner uses disposable PostgreSQL and isolated synthetic provider
fixtures. No live Payluk request, release, commission transfer or withdrawal was
executed. No bank receipt, current wallet balance or provider financial finality
is inferred. This operator read is not automatic commission discovery/monitoring.
The owner reports sending the clarification email; actual release, exact
commission routing/waivers and merchant payout/verification acceptance remain
pending the partner response. Item 3 remains in progress; items 4 and 5 are not
satisfied by these automated results.

# Bound commission polling — fixed Payluk item 3

Recorded 18 November 2026. Backend base `3e35781`; frontend unchanged.

Implemented durable GET-only monitoring for already-recorded commission receipts,
using the existing company-wide Payluk request budget and outbox/inbox worker.
Original source/context verification precedes and follows network I/O. Committed
claims, leases, exact event/claim correlation, bounded attempts/backoff, dead
job review and monitoring-window review preserve recoverability without duplicate
financial effects. Stable values cross transaction boundaries with production
session expiration enabled.

Successful exact reads retain encrypted timestamp-bound response evidence and
refresh persisted freshness. Budget deferral, failed reads and archive failure do
not refresh that deadline. Overdue, reviewed or expired monitors fence payout and
voluntary refund decisions independently of feature flags and current keys.
Historical commission receipts remain intact. Monitoring is configurable and
default-off; Compose ports were not changed. Test isolation clears developer
monitoring flags/settings.

Final combined suite: **355 passed, 1 skipped** in disposable PostgreSQL with
isolated synthetic canonical provider replies. The skipped case is the opt-in
credit browser journey; no UI changed. Coverage includes commission poll
success/reversal/mismatch, budget deferral, duplicate and concurrent delivery,
late superseded responses, production session expiration, changed credentials,
source/archive failures, bounded retries, overdue recovery, monitor-window/dead
job review, encrypted proof, disabled/resumed processing, configuration and
provider isolation, plus prior settlement/refund/wallet/credit/seller/payout
regressions. Fresh migration and empty downgrade/re-upgrade passed; populated
monitoring downgrade was rejected. Focused Ruff, diff checks and Compose
`config --quiet` passed.

Command:

```sh
.venv/bin/python var/private/validation/wallet_verify.py verification/test_payluk_commission_poll.py verification/test_payluk_commissions.py verification/test_payluk_commission_updates.py verification/test_refund_fee_policy.py verification/test_payluk_settlement_guard.py verification/test_payluk_reconciliation.py verification/test_payluk_settlement_cases.py verification/test_payluk_settlement_poll.py verification/test_buyer_wallet_workflow.py verification/test_buyer_wallet_contracts.py verification/test_store_credit.py verification/test_payouts.py verification/test_payout_execution.py verification/test_durable_payout_dispatch.py verification/test_payluk_seller_preflight.py verification/test_payluk_seller_settlement.py verification/test_refund_contracts.py verification/test_refund_buyer_fee.py verification/test_deadline_refund_sources.py verification/test_settings.py verification/test_isolation.py
```

The ignored runner is private test orchestration. No actual Payluk read/write,
fund release, commission transfer or bank withdrawal was executed. Tests use
PostgreSQL job consumption and synthetic API reads; they do not re-certify actual
AMQP delivery, provider capacity, fees or settlement finality. Migration head is
`c03q20261118q`.

Local bound-commission receipt/update/polling implementation is complete for this
staging scope. Actual seller release, initial commission routing/collection and
withdrawals remain item 3 work; partner contract/production capacity acceptance
and full real lifecycle acceptance remain fixed items 4 and 5. Item 3 as a whole
is not marked complete.

# Verified commission update handling — fixed Payluk item 3

Recorded 18 November 2026. Backend base `4632465`; no frontend source changed.

Implemented ID-only durable update dispatch after canonical verification,
transactional outbox/inbox application for already-bound provider resources,
indexed identity projection and authenticated historical backfill, bounded local
catch-up, and immediate safety reads before background handling. Payout requests
and pre-submission claims pause for pending/reviewed known commission evidence;
voluntary refund calculations do the same for their original paid attempt.
Historical receipt totals remain distinct from amounts safe to retain now.

Known reversals cannot be erased by a later fresh success. Unbound resources are
not assigned to an order. Conflicting signed retries preserve review holds;
identical retries do not manufacture a hold or another collection. Unreadable or
missing canonical evidence produces retained review evidence without starving
future batches. Failed handlers roll back effects and acknowledgement together.
Projection repair commits separately from commercial locks. Legacy adverse
settlement snapshots without transaction IDs retain their existing protection.

Final verification: **282 passed, 1 skipped** across the combined financial suite.
The skipped case is the explicitly opt-in credit browser journey; no UI changed.
Fresh upgrade to `c03p20261118p`, empty downgrade/re-upgrade and populated
commission-evidence downgrade rejection passed. Focused Ruff and diff checks
passed. Tests use disposable PostgreSQL, isolated Redis and synthetic provider
responses. The update tests exercise signed intake, actual canonical verification,
real PostgreSQL jobs/inbox transactions, retries, concurrent sweeps, backfill,
early reversals, source corruption, pre-worker financial fences and reviewed
notification conflicts. Worker registration is checked with a synthetic AMQP
configuration; this does not re-certify actual AMQP delivery or Payluk behaviour.

Command:

```sh
.venv/bin/python var/private/validation/wallet_verify.py verification/test_payluk_commission_updates.py verification/test_payluk_commissions.py verification/test_refund_fee_policy.py verification/test_payluk_settlement_guard.py verification/test_payluk_reconciliation.py verification/test_payluk_settlement_cases.py verification/test_payluk_settlement_poll.py verification/test_buyer_wallet_workflow.py verification/test_buyer_wallet_contracts.py verification/test_store_credit.py verification/test_payouts.py verification/test_payout_execution.py verification/test_durable_payout_dispatch.py verification/test_payluk_seller_preflight.py verification/test_payluk_seller_settlement.py verification/test_refund_contracts.py verification/test_refund_buyer_fee.py verification/test_deadline_refund_sources.py
```

The ignored runner is private validation infrastructure, not an application
provider adapter. No actual Payluk call, fund release, commission transfer or
withdrawal was executed. Automatic application of verified updates and local
catch-up are implemented; polling Payluk when a commission webhook is absent is
not. Initial routing/collection, actual release, merchant verification/payouts,
partner contract acceptance and the real lifecycle remain pending in fixed
items 3–5. No item has been renumbered or marked fully complete by this evidence.

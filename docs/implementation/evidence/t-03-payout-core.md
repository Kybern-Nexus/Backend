# T-03 payout reservation/execution core evidence

2026-10-27, local cumulative work on Backend `d838b46` / Frontend `7ae4996`.
The attached cumulative source snapshot is the latest T-03 source evidence.
T-03 remains in progress; live financial release/withdrawals are not activated.

## Implemented and verified

Trusted, expiring/revocable KYC+bank attestations bind the current beneficiary per
store/provider. Internal requests require exact provider quotes (gross/fee/bank
net/minimum/maximum/expiry), owned store authority and eligible available proceeds.
Atomic reservations span item/order allocations without using held/disputed or
recovery money. Submission commits its fence before external I/O; crash/timeout
recovery uses lookup only, never a second submit. Default/incorrect adapters cannot
claim submission. Provider event/operation identity, replay, stale observations and
contradictory outcomes are checked; store reconciliation gates prevent reuse.

Failures/reversals restore only explicit provider-confirmed returned amounts.
Unknown returns stay processing, retained fees are conserved, and recovery holds
are respected. Tests include one payout spanning two separately funded orders,
exact proportional fee-return arithmetic and no duplicate cash/ledger effects.
Immutable evidence/state bindings, private merchant history and disabled public
payout commands are tested through real cookie/CSRF authentication.

## Commands and results

```sh
# Backend focused: 65 passed in 16.96s
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_payouts.py verification/test_payout_execution.py verification/test_telemetry.py -q --tb=short --maxfail=3

# Complete backend/broker regression: 784 passed in 127.66s
env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH .venv/bin/python scripts/run_local_broker_verification.py

# Fresh/empty roundtrip, immutable eligibility history, populated rollback,
# cumulative receipt scope and DST-safe 72-hour backfill: PASS
.venv/bin/python scripts/verify_fulfilment_migration.py
```

Ruff F, whitespace, credential-shaped scan and preserved Compose/env checks passed.
The telemetry vocabulary test flushes individual operations to avoid overflowing
its intentionally small test exporter queue; production limits were not loosened.
No UI runtime changed in this payout slice. The receipt UI's previous production
build and 30-browser-test evidence remain in E-T03-001; new payout HTTP boundaries
were validated with real persisted sessions/CSRF via TestClient, not a fabricated
browser payout success. Only isolated/disposable databases were migrated. No live
KYC, bank, provider statement, payout, escrow, AI, email or carrier calls occurred.

## Not complete / no false acceptance

Actual item release still needs authoritative dispute/quantity coverage and
partner release authority. Provider SDK/signature/KYC/bank/quote adapters, durable
production payout dispatch wiring, full external statement reconciliation and a
controlled support process for contradictory financial facts are unfinished.
Quarantine is not an automated money-repair decision. Live provider onboarding and
sandbox acceptance remain explicitly user-deferred. There is no public eligibility
setter, financial success bypass or active default payout adapter.

See [payout contracts](../../commerce/payout-orchestration.md). Work remains local,
uncommitted and unpushed until explicitly recorded otherwise.

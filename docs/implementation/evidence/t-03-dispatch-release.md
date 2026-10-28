# T-03 durable dispatch and guarded release evidence

2026-10-27, cumulative local work on Backend `d838b46` / Frontend `7ae4996`.
Latest source hashes are in `t-03-dispatch-release-source-snapshot.json`.
T-03 remains in progress and public money movement remains unavailable.

## Implemented

Atomic payout reservation→ID-only outbox work, allowlisted database consumer,
post-commit async dispatch, persisted execution leases/watchdogs, crash recovery,
lookup-only uncertain retries, bounded escalation and no-adapter waiting/resume.
Server-configurable lease/delay/budget values do not install a provider adapter.
Private merchant history now includes execution status without exposing provider
references or beneficiary tokens.

Internal item release requires complete versioned receipt/dispute/refund coverage
and a matching normalized provider approval. Exact item/quantity caps, causal
receipt/deadline checks, cumulative kobo rounding, event/operation alias dedupe,
immutable evidence and atomic held→available booking are verified. Default missing
coverage never means no dispute. An old approval cannot borrow automatic
eligibility that matured only when it was processed later. No source/adapter is
active by default and no public approval setter exists.

## Verification

```sh
# Focused dispatch/release/payout/receipt/HTTP/telemetry: 105 passed in 41.68s
# before the additional delayed-approval timing regression
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_durable_payout_dispatch.py verification/test_guarded_item_release.py verification/test_payouts.py verification/test_payout_execution.py verification/test_receipt_confirmation.py verification/test_telemetry.py -q --tb=short --maxfail=3

# Final complete suite, including delayed-approval guard:
# 796 passed in 116.66s
env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH .venv/bin/python scripts/run_local_broker_verification.py

# Fresh/empty roundtrip, immutable eligibility/receipt/release history,
# populated release rollback refusal, cumulative scope and DST backfill: PASS
.venv/bin/python scripts/verify_fulfilment_migration.py
```

Changed runtime/new tests: Ruff F, whitespace, source hashes, credential-shaped
scan and unchanged Compose/env checks passed. Existing application images were
not redeployed; only `backend_verify` and disposable scratch databases migrated.
No live provider, KYC, bank, escrow, statement, AI, email or carrier call occurred.
Frontend runtime is unchanged in this slice; the earlier receipt build/browser
evidence remains E-T03-001. Payout HTTP safety is exercised by genuine persisted
cookie/CSRF tests, never a synthetic public money-movement route.

## Remaining acceptance

Real T-04 item/quantity coverage and accepted financial-provider approvals remain
unavailable. Release-request/provider-call orchestration, complete external
statement matching, controlled support resolution of contradictory financial
facts and platform commission-release authority remain unfinished. Actual
SDK/signature/KYC/bank/quote adapters and sandbox acceptance remain user-deferred.
A `needs_review` phase is escalation, not an invented refund or failed payment.

See [contracts](../../commerce/dispatch-and-item-release.md). Changes remain local,
uncommitted and unpushed until explicitly recorded otherwise.

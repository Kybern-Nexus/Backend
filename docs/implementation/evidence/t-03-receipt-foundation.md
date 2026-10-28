# T-03 receipt/review first-slice evidence

2026-10-27. Local work on Backend `d838b46` / Frontend `7ae4996`; exact
source hashes are attached separately. This is not complete T-03 acceptance.

Implemented: immutable exact item/quantity buyer acknowledgments, owned private
cookie/CSRF API, positive bounded/cumulative quantity checks, whole physical base
items for counted goods, uncertain-retry fingerprinting, original handover-based
three-day persisted deadlines, allowlisted DB-only review handler and approved
buyer item-selection UI. Every review remains financially blocked while dispute
and custody authority are unavailable. Receipt does not move held proceeds.

## Verified commands

```sh
# Focused ownership/quantity/replay/deadline/HTTP/telemetry checks:
# 60 passed in 11.71s (before the additional counted-goods regression)
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_receipt_confirmation.py verification/test_fulfilment_lifecycle.py verification/test_fulfilment_lifecycle_http.py verification/test_telemetry.py -q --tb=short --maxfail=3

# Final backend/broker suite includes counted-goods guard:
# 730 passed in 93.53s
env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH .venv/bin/python scripts/run_local_broker_verification.py

# Disposable database: PASS
.venv/bin/python scripts/verify_fulfilment_migration.py

# Frontend production webpack build/type checking: PASS
NODE_EXTRA_CA_CERTS="$CODEX_PROXY_CERT" npm run build -- --webpack

# Baseline unchanged: 4 existing errors / 1 warning, no new findings
npm run lint:baseline

# Browser: 30 passed in 4.0 minutes
MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e -- --max-failures=1
```

Migration proof covers fresh/empty roundtrip, historical handover backfill,
immutable receipt evidence, aggregate quantity limits and populated rollback
refusal. The disposable database uses `America/New_York` and a handover across
the November DST boundary: the deadline remains exactly 72 elapsed hours later.
Only verification/disposable databases were migrated; app containers were not
redeployed. No live bank, escrow, gateway, email, AI or carrier calls were made.

The initial full regression exposed test-fixture cleanup ordering: order deletion
left orphaned scheduled review jobs. Cleanup now removes only each fixture's
owned job references before deleting its orders. Existing orphan test references
were removed only from `backend_verify`; the final full regression passes.
Runtime history is not purged by these verification helpers.

The final browser flow extends actual funded pickup→handover with named item
selection, explicit satisfactory-receipt acknowledgement, persisted confirmation
and unchanged merchant held/available balances. No synthetic receipt/release
endpoint replaces the real owned API. Codes remain absent from order exports.

Final browser result: **30 passed in 4.0 minutes**. Visual review of
`/tmp/martsplaza-t03-receipt-confirmed.png` confirms named item quantities,
persisted receipt acknowledgment and clear pending-release copy.

## Still unfinished

T-03 remains **in progress**. Actual release needs authoritative item/quantity
holds/dispute coverage and partner-confirmed custody/release evidence. Trusted
KYC and bank-verification facts, available-proceeds payout earmarking,
provider-neutral requests, timeout lookup, reversal/failure and reconciliation
are still local implementation work. Live partner protocol/fees and sandbox
acceptance remain user-deferred. No public release/withdrawal bypass is enabled.

See [receipt contracts](../../commerce/receipt-confirmation.md) and the tracker.

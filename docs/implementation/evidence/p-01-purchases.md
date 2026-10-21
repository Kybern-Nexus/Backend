# P-01 — trusted purchase-history consumer

2026-10-21. Local backend continuation. No migration, frontend change, runtime
rebuild, provider request, push or deployment.

Added an internal typed local-commerce history port and integrated its validated
aggregate into the deterministic engine's existing customer eligibility. The live
source deliberately remains unavailable until authoritative commerce completion
exists. This is consumer integration tested with synthetic sources, not a working
paid-order producer or a claim of real verified customers.

Complete lifetime buyer/store coverage, exact counts, scoped UUIDs, aware bounded
freshness and ledger provenance are mandatory. Unknown evidence does not imply
zero purchases. Invalid scope/staleness cannot activate customer pricing. Ledger
errors precede writes; lost-ack replays avoid another source read; provenance-only
refreshes cannot reset bargaining memory. Audit remains private; public reasons
contain no counts or revision data. No client/model input can choose the source.

Targeted command: MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest
verification/test_pricepal_purchase_service.py verification/test_pricepal_purchases.py
verification/test_pricepal_service.py verification/test_pricepal_context.py
verification/test_pricepal_engine.py -q --tb=short

Result: **79 passed in 4.92s**. Selected Python Ruff F and whitespace checks pass.
Full backend result recorded below. No frontend checks were required or claimed.

Dependency clarification: the source consumer belongs to P-01; the authoritative
producer must be wired with downstream T-01/T-02/T-04 payment, verified fulfillment
and resolution work. Requiring that producer before P-01 would create a cycle.
The tracker now distinguishes source activation from this consumer's acceptance.
Public-comparison eligibility and final P-01 scenario mapping remain open.

Full isolated backend command `.venv/bin/python scripts/run_local_broker_verification.py`:
**259 passed in 37.61s**. Provenance:
[source snapshot](p-01-purchases-source-snapshot.json).

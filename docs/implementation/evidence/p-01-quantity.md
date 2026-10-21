# P-01 — merchant-defined quantity incentives

2026-10-21. Local continuation; source hashes recorded separately. No migration,
push, deployment, host-port change or running development image rebuild.

Added optional large_order_minimum_base to immutable product policies. Default
null disables eligibility. Non-null store-wide thresholds are rejected. The
existing exact catalog decimal validator enforces positivity, six decimal places,
no floats/booleans/exponents and the quantity bound. Policy JSON and HTTP responses
preserve exact decimal strings; older policies receive the disabled default.

The trusted service compares converted/validated selected base quantity to the
threshold inclusively. Eligibility plus the enabled larger_orders priority adds
150 times ordered priority weight bps to the existing headroom concession budget.
The existing 6000-bps cap, floor, scarcity adjustment and consent/authority checks
remain in force. The strategy is versioned pricepal-v2. Old recorded commands
still replay their immutable results; new decisions use current policy/version.

Private audit retains source, base unit, selected base quantity and threshold.
Public output receives only the finite quantity_pricing reason. Clients cannot
supply eligibility. This creates no offer, agreement or stock reservation.

Product preferences display the named product and base unit, permit setting an
exact threshold and clearing it to disable. Store preferences direct merchants
to each product. No entity IDs are displayed.

Validation includes exact threshold boundaries, disabled/unselected incentives,
product scope, invalid inputs, immutable JSON serialization, unit equivalence
(four 250g cups = 1kg, not 4kg), client forgery rejection and randomized money/
repeat invariants across priority order, scarcity and quantity eligibility.

Results:
- Full isolated backend command `.venv/bin/python scripts/run_local_broker_verification.py`:
  **231 passed in 80.74s**.
- Initial targeted PricePal suite before the final additional forgery case:
  **50 passed in 6.61s**; the full suite above includes the final sources.
- Frontend type check passed; selected changed application/test Python Ruff F
  checks passed. Build/browser results recorded below.

P-01 remains in progress. Verified completed-sale history and trustworthy public
comparison eligibility remain unavailable; unknown context does not become zero
purchases or an authorized competitor-price adjustment. Final scenario acceptance
remains pending. The quantity-incentive implementation is complete for this slice.

Final frontend verification: production webpack build passed; selected ESLint
and Prettier checks passed; **10 browser scenarios passed (1.4m)**, including
saving, reloading and clearing the product threshold. Source provenance:
[p-01-quantity-source-snapshot.json](p-01-quantity-source-snapshot.json).

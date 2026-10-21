# P-01 — public comparable observations

2026-10-21. Local continuation from Backend b8e6fb9. No frontend changes,
new migration, container rebuild, deployment or push.
[Source snapshot](p-01-comparables-source-snapshot.json).

Added live PostgreSQL public-listing observations to the private decision audit.
Exact public catalog matching, effective variant asking prices, source IDs and
versions, observation time, visibility/availability checks and a 20-row cap are
explicit. A 21st result signals truncation. No competitor private floor or chat
column is loaded. This context does not enter buyer output or change concessions.

Catalog matches cannot prove identity, condition, delivery terms or selected
quantity eligibility. Each remains explicitly unverified, so pricing_eligible is
false. This slice does not claim a market-wide lowest price, trusted equivalence,
or completed P-01. Verified commercial history, comparison eligibility and
merchant-defined quantity incentives remain follow-up work.

Tests cover provenance/public field allowlisting, own-store exclusion, unit
mismatch, draft/inactive/empty/closed/deleted sources, sample bounds and variant
asking overrides without private-price leakage. Unique synthetic product names
isolate comparison candidates from unrelated verification fixtures. An earlier
run overlapped verification processes and is not used as final full-suite evidence.

Validation: final sequential backend result recorded below. Selected Ruff F,
tracker validation and git diff whitespace checks pass. No frontend verification
is claimed for this backend-only change. Catalog query load/index sizing remains
release performance work.

Final sequential command: `.venv/bin/python scripts/run_local_broker_verification.py`
— **223 passed in 34.25s**.

# P-01 — store-scoped history context

2026-10-21. Local continuation after pushed Backend b8e6fb9 / Frontend 4c67a9c.
The store setup review fixes are pushed; this P-01 slice is uncommitted.
[Source snapshot](p-01-history-source-snapshot.json).

Added a bounded 90-day/50-record source adapter over immutable same-conversation
PricePal decisions from other selections. Source IDs/times and exact variant,
unit and quantity are retained for interpretation. It is private audit context,
not purchase proof, a new merchant permission, or public-response model input.
Unknown purchase history stays null; another buyer/store cannot enter context.
Pricing is unchanged and context does not reset concession memory/fingerprints.

Executed targeted PostgreSQL/service/kernel verification: **37 passed in 2.98s**,
including four new tests for evidence provenance, no inferred purchases, absent/
expired history, buyer/store isolation and sample/truncation bounds. Selected Ruff
F checks, diff and tracker validation passed. The preceding setup checkpoint's full
212 backend checks and nine browser scenarios remain historical evidence, not a
new full-suite execution of this slice. No new migration or frontend change.

P-01 remains in progress. Next: provenance-checked public comparable context and
trusted commercial history/quantity eligibility ports; never substitute current
chats or suggested prices for paid sales. The development containers were restored
healthy to their existing images, which predate this source-only continuation.

# P-01 — final acceptance

2026-10-21. Scope: authoritative negotiation decision kernel and transactional
consumer boundary. P-01 acceptance criteria passed; detailed scenario matrix and
review: [p-01-acceptance.md](../../pricepal/p-01-acceptance.md).
[Final source snapshot](p-01-completion-source-snapshot.json).

Completed verified comparison consumer with explicit selection, identity,
condition, delivery basis, quantity, public availability, different-store,
freshness and provenance gates. Eligible totals apply only a bounded +/-500-bps
headroom adjustment, under the existing 6000-bps cap and immutable private floor.
The production source remains unavailable until E-01 supplies verified equivalent
public evidence. Current catalog candidates do not acquire authority merely by
matching text. Positive-path tests use synthetic internal sources, explicitly.

General review also tightened trusted snapshot boolean validation and added
catalog lookup/history indexes through reversible p01f812bc901a. Reviewed private
projection, consent/exception handling, policy/controller/catalog fences, immutable
command replay and source failures. No unresolved correctness finding remains in
this reviewed decision scope. No complete-marketplace security audit or load
certification is claimed. See acceptance document for remaining release obligations.

## Executed final checks

- `.venv/bin/python scripts/run_local_broker_verification.py`: **299 passed in
  37.40s**, including real local PostgreSQL/Redis/broker and isolated search work.
  This includes all final P-01 source contracts and integration tests, 2000 seeded
  price/repetition invariants across priority/context combinations, authority,
  concurrency, private audit, idempotency and source isolation checks.
- Targeted PricePal suite before the final three strict-boolean cases:
  **116 passed in 10.35s**; final full suite above includes those added cases.
- `PYTHONPATH=. .venv/bin/python scripts/verify_pricepal_migration.py`:
  Disposable synthetic database: empty -> head p01f812bc901a -> s01d054ab31bc ->
  head passed; both new indexes inspected. Scratch database removed in finally.
  The P-01 migration was verified in the disposable database; the isolated verification
  database was subsequently upgraded to current head during P-03 preparation.
- `PYTHONPATH=. .venv/bin/python scripts/verify_pricepal_startup.py`:
  Source API lifespan smoke: service.starting -> service.ready -> service.stopping;
  Redis initialization passed, root returned 200 and both PricePal evaluation/audit
  paths were present in OpenAPI. Synthetic isolated settings only.
- Selected final application/migration/test Ruff F checks, tracker validation and
  repository diff whitespace checks passed.
- No frontend source change in this completion turn; the preceding quantity/UI
  checkpoint's production build and ten browser passes remain historical evidence,
  not a new browser execution of this backend-only work.

## Completion boundaries and handoff

P-01 implements the engine, trusted source consumers and unknown-data behavior.
T-01/T-02/T-04 must produce verified purchase aggregates; E-01 must produce verified
public comparisons. Neither integration is enabled by synthetic test evidence.
These follow-ups are explicit in their task next-actions and do not create a
circular prerequisite for the P-01 consumer. No first-purchase/loyalty/market claim
is fabricated when a source is absent.

P-03 is next: immutable offers, per-offer 24-hour expiry, scoped seller exception
validation, summary acceptance and conversation cards. It must revalidate current
authority/catalog/stock instead of treating a historical decision as a binding deal.
P-02 handles constrained conversational rendering/orchestration. PricePal's full
buyer bargaining experience is delivered across those tasks.

Changes are local on development, not committed/pushed or deployed. Existing
running development images/database were not refreshed. No credentials, host
ports, data volumes or real accounts were modified by this completion work.

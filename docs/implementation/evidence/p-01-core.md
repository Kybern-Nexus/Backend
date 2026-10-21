# P-01 first slice — deterministic pricing authority

2026-10-21 UTC. Result: passing slice checks; P-01 overall remains in progress.
Backend base 6ef3e67. Source identity: [manifest](p-01-core-source-snapshot.json).
[Detailed rules, boundary, API and limitations](../../pricepal/decision-engine-v0.1.0.md).
Frontend is unchanged at 3924ab9. Work is uncommitted and unpushed.

Implemented a model-independent exact-money kernel and transactional buyer evaluation
API with controller/policy fencing, current catalog/stock checks, immutable ledger,
command retry/concurrency protection, bounded public projection and merchant-only
private audit. Contextual target evaluation is distinct from merely meeting the
floor. Stored high-water bids stop concession farming through repetition. Only
small configured below-minimum gaps with explicit readiness and waiting consent
can create a pending review; no engine action creates a below-minimum approval,
offer, accepted deal, order or reservation.

## Executed checks

- `.venv/bin/python scripts/run_local_broker_verification.py`: **204 passed in
  27.72s**, no skips; isolated backend_verify, Redis15, RabbitMQ verification vhost
  and generated Elasticsearch prefixes. Includes existing identity, catalog,
  conversation and real broker checks, email follow-up checks and **33 new P-01
  tests**. The generated invariant test exercises 2000 seeded exact-money cases.
- New tests cover PP-02/03/04/05/06/07/08/30/31 within this slice: contextual
  above-floor bids, last-price reason codes, repeated bids, zero/default and capped
  review ranges, first-buyer readiness/consent, strict untrusted inputs, no private
  generation fields and no learned-permission input path. They do not claim a
  natural-language response or historic/comparable source adapter exists.
- Real PostgreSQL checks cover identical concurrent commands, rollback, immutable
  audit, conflicting retries, stale epochs, merchant/manual authority, repricing,
  scoped review and unchanged stock reservation. HTTP checks exclude private
  fields from buyer results; buyer/private-audit denial and merchant authorization
  are exercised. Existing cookie/CSRF tests remain in the passing full suite.
- Disposable database: empty → head p01c943fa20ab → d04b832e91fa → head passed;
  scratch database dropped in finally. Isolated verification database upgraded.
  The normal development database/image was not upgraded/rebuilt for this slice.
- Selected new-source Ruff F checks, repository diff whitespace check and tracker
  validation passed. No frontend source changes or new browser UI were introduced.

## Corrections and remaining work

Initial database tests found tuple/list differences between a new result and a
JSONB retry; public projections now normalize to JSON before storage/return.
The first full suite also caught Mailpit's memory cap pushing aggregate Compose
limits beyond the existing 6-GiB budget. The running production-mode frontend used
about 54 MiB; its development Compose cap was reduced from 384 to 256 MiB, bringing
all configured limits including Mailpit/migration to **6112 MiB**. The live local
frontend was adjusted, remained healthy and its login returned HTTP 200. This is
not load/capacity certification. Cgroup OOM-kill count stayed at the historical
352 through this slice; LOCAL-01/R-02 remain open. No data volumes were reset.

DEC-13 is resolved for this conservative versioned algorithm. P-01 criterion 1
remains pending: verified store-local purchase/outcome/history patterns and
comparable-price freshness, matching and provenance still need source adapters.
Merchant-defined larger-order incentives also need explicit eligibility. Unknown
purchase counts do not qualify a buyer for an introductory/loyalty claim.
No request accepts client history, chat instructions, competitor assertions or
learned price permissions as facts. These remaining integrations are explicit
P-01 work; conversational rendering is P-02, binding offers/exceptions/agreements
are P-03 and commerce history integration depends on its authoritative records.
The existing conversation workspace continues to state that automated replies are
unavailable. These API decisions are not a finished buyer bargaining experience.

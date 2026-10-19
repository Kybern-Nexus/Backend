# MartsPlaza implementation plan

Version: 0.2.0  
Date: 2026-10-19  
Status: Ready to begin foundations; delivery/financial production dependencies open

Current baseline: [product v0.5.0](../product/specification-v0.5.0.md),
[architecture v0.5.0](../architecture/design-v0.5.0.md),
[PricePal](../pricepal/specification-v0.1.0.md),
[observability](../observability/contract-v0.1.0.md),
[frontend delivery](../frontend/performance-seo-v0.1.0.md), and
[readiness gates](../readiness/contract-v0.2.0.md).

This is a dependency-ordered backlog, not a claim that the future platform is
implemented. Earlier runtime/dependency work is a baseline, not completion of the
new product. No additional requirements interview is necessary to begin foundation
work. Resolve genuinely blocking decisions at the affected slice, not by silently
inventing policy or waiting for every external vendor before doing anything.

## 1. Scope and working rules

- Backend remains a modular FastAPI monolith with separately scalable workers;
  Next.js serves the web experience.
- PostgreSQL owns durable application data; RabbitMQ/Celery execute background
  work; Redis supports cache/pub-sub; Elasticsearch owns rebuildable search views.
- All provider/infrastructure endpoints and secrets are configuration. Incompatible
  vendor APIs require adapters, not rewritten business rules.
- Tests, security and telemetry accompany each slice. Frontend/API contracts and
  meaningful user paths progress together, not as disconnected feature piles.
- Use additive migrations/backfills with inspected data and compatibility plans.
  Preserve existing working-tree changes and local secrets. No destructive reset,
  production deployment, real transfer, email blast, or data import is implied.
- Keep first-release scope from the product baseline. Advanced scope is not
  silently promoted, and approved push/item-level-hold requirements are not dropped.

## 2. Foundations — first implementation batch

All items below are **planned**, not completed by this document.

| Task | Deliverable | Exit check |
| --- | --- | --- |
| F-01 Baseline/CI triage | Reviewed existing changes, regression baseline, frontend lint/tooling findings classified, CI secret-artifact risks identified | Preserve 13 existing focused checks; reproducible locks/build; actionable findings with owners |
| F-02 Settings and adapters | Validated settings, explicit environment selection, public/private configuration separation and provider interfaces | No hardcoded vendor endpoints/secrets in business logic; missing required capability fails clearly |
| F-03 Development Compose | Pinned PostgreSQL/Redis/RabbitMQ/Elasticsearch, API, worker, frontend and observability services; volumes/health checks/private admin access | Documented startup/shutdown/restore; profile resource budgets measured against the environment's 8 GiB memory limit |
| F-04 Durable execution | Transactional outbox, publish confirms, idempotent worker skeleton, persisted deadlines, retry/DLQ/replay controls | Worker/broker crashes and duplicate messages recover without lost or duplicated logical work |
| F-05 Observability foundation | OTel/Collector, structured redacted logs, base metrics, trace propagation, safe diagnostics | One synthetic API→outbox→broker→worker flow traceable; Collector failure does not break command/audit durability |
| F-06 Test/security foundation | Isolated databases/queues/indexes, deterministic clocks, boundary fixtures, CI checks, initial threat model | Synthetic-only tests cannot accidentally target production; negative access and secret-export checks run |

Choose supported, compatible versions before pinning the newly introduced service
images/clients. Do not infer that the full development stack fits in 8 GiB; measure,
set limits and use documented profiles while preserving required full-flow testing.
Managed production endpoints replace local service settings; development single-node
topology is not a production availability claim.

## 3. Domain foundation batches

| Batch | Deliverables | Product/verification references |
| --- | --- | --- |
| D-01 Identity and stores | Owner-only single store, guest continuity, scoped sessions/social contract, verification states, public store identity/hours/presence | MER/STO/BUY; INV-01/02; MP-01/02/03 |
| D-02 Catalog and inventory | Category attributes, variants, exact units/conversions, effective private minimum validation, stock movements and external sales | CAT; INV-02/05; PP-01; MP-04/05 |
| D-03 Search and media | Public versioned Elasticsearch mapping, scope/facets/geo, outbox indexing, replay/delete/rebuild, safe image/media delivery | DIS/WEB; MP-02/05/17; frontend/cache privacy checks |
| D-04 Conversations and policy | Ongoing store relationship, separate negotiations, confirmed facts, merchant defaults/versions, controller state | BUY/NEG; INV-01/02/03/12; PP-12/13/14/27/28 |

Before D-02 contracts, fix money/quantity precision, unit conversion and rounding
semantics. Before D-03 define public projections and index deletion/version rules.
Before D-04 define seller-offer confirmation; never convert ambiguous text into
authority. These are bounded design decisions inside implementation, not excuses
to rewrite approved product behaviour.

## 4. PricePal and commerce batches

| Batch | Deliverables | Acceptance focus |
| --- | --- | --- |
| P-01 Decision engine | Policy evaluation independent of model, contextual concessions, exception screening, private/public decision projections | All applicable PP scenarios; reproducible outcomes; no minimum disclosure/unauthorized acceptance |
| P-02 Conversation orchestration | Scoped context, structured interpretation, clarification, truthful response, handoff/resume, AI failure/abuse control | Explicit engine commands, model cannot bypass authority; takeover race and prompt-injection checks |
| P-03 Offers and UI | Immutable offers, expiry, summary card, explicit acceptance, scoped seller exceptions, ongoing conversation frontend | PP-15–22 and PP-30–32; INV-03/04 |
| C-01 Cart/checkout | Durable store-grouped cart, guest linking, variant/quantity/terms validation, one-store order/payment | ORD/BUY; MP-01/06; no client price/seller authority |
| C-02 Stock/payment protocol | Reservation policy, exact competing allocation behaviour and provider-compatible payment confirmation | INV-05/06/07; PP-23–26; financial partner protocol decision required |

Model adapter/provider and interpretation confidence strategy must be selected for
P-02. A deterministic engine and test scenarios can be built without choosing a
final model vendor. No model receives automatic financial authority.

## 5. Financial, fulfilment, and after-sales batches

| Batch | Deliverables | Blocking input / evidence |
| --- | --- | --- |
| T-01 Financial records | Exact item/quantity allocations, ledger model, fee/discount/delivery mapping, reconciliation | Financial-partner custody/protocol and fee rules validated; balanced/conserved amounts |
| T-02 Delivery/pickup | Provider/merchant options, quotes, deadlines, buyer-held handover proofs, timeline | Nationwide serviceability, code/fallback evidence and item/shipment mapping |
| T-03 Release and payouts | Handover deadlines, item release, eligibility, partial seller payout and bank verification | Real partner contract tests; duplicate/uncertain-operation and reconciliation checks |
| T-04 Cancellation/disputes | Paused dispatch, retention offers, item holds, support decisions, 48-hour review and escalation | Concurrency checks, financial recovery after release policy, assigned support roles |
| T-05 Returns/refunds | Return proof, three-day seller window, return waiver, secure refund details, partner refund | Return/food policy, fee/delivery allocations, bank/partner capability and partial refund checks |

These production integrations are blocked until their external contracts and
business semantics are confirmed. Interfaces and deterministic local fixtures may
be built first, but sandbox/stub success cannot mark a real-fund launch gate passed.

## 6. Experience and release integration

- Implement product feed, scoped store search, likes/private saves, interests and
  measured personalization with cross-store privacy boundaries.
- Implement verified product/store reviews with immutable originals, merchant
  replies and buyer follow-ups; encourage resolution without blocking honest reviews.
- Integrate the merchant decision/fulfilment/activity/proceeds workspace and human
  support workflows with access controls and evidence visibility.
- Deliver in-app, push and email notifications across all relevant states. Test
  retry/deduplication, accurate channel outcomes, reminders and deep links.
- Apply optimized media, CDN cache boundaries, public rendering/SEO, accessibility
  and browser performance throughout. Do not defer them all to a final polish step.
- Run end-to-end, failure, performance, independent security, restore and incident
  exercises against the exact release candidate. Complete G-01–G-08 with evidence.

## 7. Cross-cutting completion matrix

For each batch track: planned/in-progress/blocked/verified, owner, linked
requirements, schema/API/event contracts, tests and negative cases, migrations,
telemetry/audit, runbook, evidence revision, remaining risk and next dependency.
All batches above start **planned**; financial/delivery blockers are explicitly
pending, not assumed resolved. Actual owners must be assigned rather than inferred.

The readiness evidence register contains gate-level sign-off; this backlog records
engineering delivery. A batch completing does not mean production launch is approved.

## 8. Immediate next action

Begin F-01/F-02: inspect the existing changes, establish isolated verification and
configuration boundaries, then pin the new Compose services and implement one
traceable, durable outbox/worker flow. Keep existing development data and secrets
intact. Advance to domain batches using reviewed contracts and scenario-based tests.

Version history: 0.1.0, 2026-10-19 — initial actionable implementation backlog;
no tasks marked complete and no runtime code changed by writing this plan.

Browser-auth update, 2026-10-19: version 0.2.0 requires
[the HTTP-only cookie contract](../security/browser-auth-v0.1.0.md) and AUTH-01–AUTH-06
in the identity batch, security tests and G-03 evidence. Cover CSRF/same-site sibling
origins, cookie attributes, revocation, OAuth, guest linking, SSR/realtime and
removal of localStorage bearer credentials. Existing authentication is not yet
migrated; foundation planning must include the deliberate cutover.

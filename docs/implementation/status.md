# MartsPlaza implementation status

> Generated from tracking/work-items.json. Update the source and regenerate; do not edit this dashboard by hand.

Snapshot updated: 2026-10-19. Plan: 0.3.0. Current focus: **F-02 — Validated configuration and provider boundaries**.

**1 of 32 new-baseline tasks verified.** This counts verified tasks, not feature completeness or launch approval. Historical baseline checks are recorded separately.

No code scan, provider call, test execution or deployment is performed by this generator. A referenced report must be reviewed; structural validation cannot prove that its claims are true.

## What comes next

Ready to start / continue.

F-01 → F-02 → F-06 → F-03 → F-04 → F-05 → D-01 → D-02 → D-03 → D-04 → P-01 → P-03 → P-02 → C-01 → C-02 → T-01 → T-02 → T-03 → T-04 → T-05 → E-01 → E-02 → E-03 → E-04 → E-05 → E-06 → E-07 → R-01 → R-02 → R-03 → R-04 → R-05

The line above is one valid topological order, not a mandatory serial schedule. Ready work can proceed when its own dependencies/decisions are satisfied. Phase groups are for readability; notification foundations can begin before all transactional features finish.

## Current state counts

| State | Tasks |
| --- | --- |
| planned | 31 |
| in_progress | 0 |
| blocked | 0 |
| implemented | 0 |
| verified | 1 |
| deferred | 0 |

## Historically verified development baseline

| Record | Evidence | What it does not establish |
| --- | --- | --- |
| B-01 — Local PostgreSQL/Redis and API baseline | [Historical report](../maintenance/dependencies-2026-10-19.md) | Prior local startup/migration checks; not the new Compose/worker/search stack. |
| B-02 — Backend direct database access and stable runtimes | [Historical report](../maintenance/dependencies-2026-10-19.md) | 13 focused checks and dependency upgrade recorded; not the future domain, ledger or browser-cookie implementation. |
| B-03 — Frontend dependency/build baseline | [Historical report](../maintenance/dependencies-2026-10-19.md) | Prior type/build/startup passed; 18 lint errors, no frontend test coverage and dev tooling advisories remain. |

## 1. Engineering foundations

Isolated, configured, observable API-to-worker flow survives retries and restarts.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [F-01 — Baseline and CI/security triage](#f-01) | verified | Codex (engineering implementer) | Verified |
| [F-02 — Validated configuration and provider boundaries](#f-02) | planned | Unassigned (engineering) | Ready to start / continue |
| [F-06 — Isolated tests and threat-model foundation](#f-06) | planned | Unassigned (engineering) | Ready to start / continue |
| [F-03 — Pinned development Compose stack](#f-03) | planned | Unassigned (engineering) | Needs F-02, F-06 |
| [F-04 — Durable outbox, queues and deadline skeleton](#f-04) | planned | Unassigned (engineering) | Needs F-03 |
| [F-05 — OpenTelemetry and diagnostics foundation](#f-05) | planned | Unassigned (engineering) | Needs F-03, F-04 |

## 2. Identity, stores and catalog

A merchant owns one store and manages accurate variant/unit stock; a guest can become a securely authenticated buyer.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [D-01 — HTTP-only identity, guest continuity and store ownership](#d-01) | planned | Unassigned (engineering) | Needs F-02, F-04, F-05, F-06; Resolve DEC-09 |
| [D-02 — Variants, units and inventory movements](#d-02) | planned | Unassigned (engineering) | Needs D-01; Resolve DEC-02 |
| [D-03 — Elasticsearch projections and public media](#d-03) | planned | Unassigned (engineering) | Needs D-02, F-04, F-05 |
| [D-04 — Store conversations, policy versions and seller control](#d-04) | planned | Unassigned (engineering) | Needs D-01, D-02, F-04, F-05; Resolve DEC-05 |

## 3. PricePal and agreements

Store-scoped conversational bargaining produces only authorized, versioned offers and explicit agreements.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [P-01 — Authoritative negotiation decision engine](#p-01) | planned | Unassigned (engineering) | Needs D-04; Resolve DEC-05 |
| [P-03 — Versioned offers, summary acceptance and conversation cards](#p-03) | planned | Unassigned (engineering) | Needs P-01, D-04 |
| [P-02 — Conversation model orchestration](#p-02) | planned | Unassigned (engineering) | Needs P-01, P-03; Resolve DEC-04 |

## 4. Checkout and payment coordination

One-store checkout preserves terms and uses a confirmed race-safe stock/payment protocol.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [C-01 — Durable multi-store cart and single-store checkout](#c-01) | planned | Unassigned (engineering) | Needs D-02, P-03; Resolve DEC-02 |
| [C-02 — Reservation and stock/payment race protocol](#c-02) | planned | Unassigned (engineering) | Needs C-01, F-04; Resolve DEC-01, DEC-02 |

## 5. Fulfilment, proceeds and after-sales

Item-level holds, handover, disputes, refunds and eligible payouts follow verified partner rules.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [T-01 — Item allocations, immutable ledger and reconciliation](#t-01) | planned | Unassigned (engineering) | Needs C-01, C-02; Resolve DEC-01, DEC-02, DEC-08 |
| [T-02 — Delivery, pickup and verified handover](#t-02) | planned | Unassigned (engineering) | Needs C-01, F-04; Resolve DEC-03, DEC-06 |
| [T-03 — Item proceeds release and seller payouts](#t-03) | planned | Unassigned (engineering) | Needs T-01, T-02, D-01; Resolve DEC-01, DEC-06 |
| [T-04 — Cancellation, item disputes and human decisions](#t-04) | planned | Unassigned (engineering) | Needs T-01, T-02; Resolve DEC-01, DEC-06, DEC-07 |
| [T-05 — Returns and bank refunds](#t-05) | planned | Unassigned (engineering) | Needs T-04, T-03; Resolve DEC-01, DEC-02, DEC-06, DEC-08 |

## 6. Complete marketplace experience

Discovery, storefronts, reviews, merchant/support workspaces and launch notification channels work together.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [E-01 — Marketplace feed and exclusive storefront experience](#e-01) | planned | Unassigned (engineering) | Needs D-03, D-01 |
| [E-02 — Likes, private saves and verified review threads](#e-02) | planned | Unassigned (engineering) | Needs E-01, T-02, T-04; Resolve DEC-06 |
| [E-03 — Merchant operational workspace](#e-03) | planned | Unassigned (engineering) | Needs D-02, P-02, T-03, T-04, T-05 |
| [E-04 — Human support workspace](#e-04) | planned | Unassigned (engineering) | Needs T-04, T-05; Resolve DEC-07 |
| [E-05 — In-app, push and email notification foundation](#e-05) | planned | Unassigned (engineering) | Needs D-01, F-04, F-05; Resolve DEC-10 |
| [E-06 — Frontend performance, media caching and SEO acceptance](#e-06) | planned | Unassigned (engineering) | Needs E-01, E-02, P-02, C-02; Resolve DEC-11 |
| [E-07 — Workflow notifications, observability and runbook integration](#e-07) | planned | Unassigned (engineering) | Needs E-03, E-04, E-05, E-06, T-05; Resolve DEC-07 |

## 7. Release evidence and operational readiness

G-01–G-08 have accountable, current evidence before production launch.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [R-01 — Critical browser/integration and invariant acceptance](#r-01) | planned | Unassigned (engineering) | Needs E-07; Resolve DEC-01, DEC-03 |
| [R-02 — Capacity, failure and sustained-load verification](#r-02) | planned | Unassigned (engineering) | Needs R-01; Resolve DEC-07 |
| [R-03 — Security assessment and remediation](#r-03) | planned | Unassigned (engineering) | Needs R-01; Resolve DEC-07 |
| [R-04 — Restore, migration/rollback and incident rehearsals](#r-04) | planned | Unassigned (engineering) | Needs R-01; Resolve DEC-07 |
| [R-05 — Launch evidence review and release decision](#r-05) | planned | Unassigned (engineering) | Needs R-02, R-03, R-04; Resolve DEC-01, DEC-03, DEC-07, DEC-08 |

## Decision register

Resolve engineering details within the affected slice. Product, financial or legal changes need the appropriate accountable decision; no provider capability is assumed.

| Decision | State / owner | Required resolution | Directly gates |
| --- | --- | --- | --- |
| DEC-01 — Financial partner custody, stock/payment protocol and operation capabilities | open / Unassigned (product/provider/legal) | Confirm actual hold/release/refund/payout/KYC and timeout/reconciliation contracts; select the stock/payment race protocol. | C-02, T-01, T-03, T-04, T-05, R-01, R-05 |
| DEC-02 — Exact money, quantities and allocation rules | open / Unassigned (engineering/product) | Select currency/minor-unit and quantity precision, conversions and rounding; finalize fee/discount/delivery allocations before dependent financial work. | D-02, C-01, C-02, T-01, T-05 |
| DEC-03 — Nationwide delivery and handover/return evidence | open / Unassigned (product/provider) | Validate provider serviceability, quotes and approved handover/return proof mappings. | T-02, R-01, R-05 |
| DEC-04 — Conversation model adapter and evaluation | open / Unassigned (engineering/product) | Select provider/data boundaries, structured extraction, evaluation and bounded failure/cost handling. | P-02 |
| DEC-05 — Negotiation policy details and seller-offer confirmation | open / Unassigned (engineering/product) | Resolve concession/intent settings and authoritative seller-text confirmation without changing approved private boundaries. | D-04, P-01 |
| DEC-06 — Deadline notices, return/food and review semantics | open / Unassigned (product/engineering) | Resolve elapsed/calendar periods, notice triggers, item-level handover, return/food and review eligibility rules at the affected slice. | T-02, T-03, T-04, T-05, E-02 |
| DEC-07 — SLOs, security scope and operational owners | open / Unassigned (product/operations/security) | Assign actual owners, targets, privileged approval/review rules, independent assessment and release evidence responsibilities. | T-04, E-04, E-07, R-02, R-03, R-04, R-05 |
| DEC-08 — Commercial fees and refund/cancellation adjustments | open / Unassigned (product/financial) | Choose actual fees/revenue policy and treatment of price changes, delivery costs, reversals and refunds. | T-01, T-05, R-05 |
| DEC-09 — Browser session topology and lifecycle | open / Unassigned (engineering) | Finalize same-origin/CSRF/opaque-session implementation, lifetime/rotation settings and token cutover under the mandatory HTTP-only contract. | D-01 |
| DEC-10 — Notification provider and push delivery | open / Unassigned (engineering/operations) | Select and configure testable email/push channels, consent and safe ingestion/provider contracts. | E-05 |
| DEC-11 — CDN/hosting integration and performance budgets | open / Unassigned (engineering/operations) | Select production cache/image/hosting integration and measured invalidation/browser targets. | E-06 |

## Task scope and evidence

Requirement references below are planned coverage, not automatic proof that a requirement is complete. Every acceptance criterion needs its own passing evidence before verification. Shared security/telemetry work still belongs to each relevant slice.

### F-01

**Baseline and CI/security triage**

Repositories: backend, frontend. Requirements: TST-*, SEC-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Continue F-02 and F-06; deployment owner reviews historical artifact exposure (BASE-01).

Acceptance:

- [x] Record existing changes and historical verification without claiming future features complete. (passed)
- [x] Classify frontend lint/tooling findings and review CI secret artifacts/permissions. (passed)
- [x] Create an actionable finding register with owner roles and next actions. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: backend:.github/workflows/build.yaml, backend:.dockerignore, frontend:.github/workflows/build.yaml, frontend:.dockerignore, frontend:scripts/check-lint-baseline.mjs, frontend:scripts/lint-baseline.json, docs/implementation/findings.md
Evidence: E-F-01-001

### F-02

**Validated configuration and provider boundaries**

Repositories: backend. Requirements: CFG-*, AUTH-*, SEC-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Define typed public/private settings and capability-oriented adapter contracts.

Acceptance:

- [ ] Define typed public/private settings and capability-oriented adapter contracts. (pending)
- [ ] Verify missing/invalid settings fail safely; secrets are redacted. (pending)
- [ ] Keep endpoints, queues, indexes, buckets, TLS and retry settings outside business policy. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### F-06

**Isolated tests and threat-model foundation**

Repositories: backend, frontend. Requirements: TST-*, SEC-*, AUTH-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Establish synthetic PostgreSQL/Redis fixtures, controlled clocks and environment guards.

Acceptance:

- [ ] Establish synthetic PostgreSQL/Redis fixtures, controlled clocks and environment guards. (pending)
- [ ] Add frontend/browser test harness and negative authorization/security fixtures. (pending)
- [ ] Record initial threat model and selected verification baseline. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### F-03

**Pinned development Compose stack**

Repositories: backend, frontend. Requirements: CFG-*, OBS-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Pin compatible RabbitMQ/Celery, Elasticsearch, Redis, PostgreSQL, API/worker/frontend and observability components.

Acceptance:

- [ ] Pin compatible RabbitMQ/Celery, Elasticsearch, Redis, PostgreSQL, API/worker/frontend and observability components. (pending)
- [ ] Provide profiles, persistent volumes, health checks and private administrative access. (pending)
- [ ] Measure startup and resource budgets against 8 GiB; verify local-to-managed endpoint configuration. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### F-04

**Durable outbox, queues and deadline skeleton**

Repositories: backend. Requirements: OBS-*, TST-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Implement atomic domain/outbox writes and confirmed RabbitMQ publication.

Acceptance:

- [ ] Implement atomic domain/outbox writes and confirmed RabbitMQ publication. (pending)
- [ ] Demonstrate idempotent Celery handling, bounded retries, failure/DLQ visibility and audited replay. (pending)
- [ ] Recover persisted deadlines and unconfirmed publications after crashes. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### F-05

**OpenTelemetry and diagnostics foundation**

Repositories: backend, frontend. Requirements: OBS-*, SEC-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Trace a synthetic API/outbox/broker/worker command with safe correlated logs.

Acceptance:

- [ ] Trace a synthetic API/outbox/broker/worker command with safe correlated logs. (pending)
- [ ] Expose bounded metrics and validate sensitive-field filtering. (pending)
- [ ] Demonstrate Collector/export outage does not break business/audit durability. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### D-01

**HTTP-only identity, guest continuity and store ownership**

Repositories: backend, frontend. Requirements: AUTH-*, BUY-*, MER-*, STO-*.

Scenarios: MP-01, MP-02, MP-03.

Next action: Implement server-validated HTTP-only browser sessions and CSRF protections with explicit lifecycle/cutover.

Acceptance:

- [ ] Implement server-validated HTTP-only browser sessions and CSRF protections with explicit lifecycle/cutover. (pending)
- [ ] Verify OAuth/guest linking, revocation, SSR/realtime and removal of localStorage bearer credentials. (pending)
- [ ] Enforce one owner-only store with public identity, presence/hours and verification state contracts. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### D-02

**Variants, units and inventory movements**

Repositories: backend, frontend. Requirements: CAT-*, NEG-03, ORD-06.

Scenarios: PP-01, MP-04, MP-05.

Next action: Define variant/unit schemas, exact shared-stock conversions and effective private minimum validation.

Acceptance:

- [ ] Define variant/unit schemas, exact shared-stock conversions and effective private minimum validation. (pending)
- [ ] Implement publication, stock movements and external-sale history with authorization. (pending)
- [ ] Verify fractional quantities, concurrent updates and unavailable variants. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### D-03

**Elasticsearch projections and public media**

Repositories: backend, frontend. Requirements: DIS-*, STO-*, WEB-*, CAT-*.

Scenarios: MP-02, MP-17.

Next action: Define allowlisted versioned public index mappings and exact store scope.

Acceptance:

- [ ] Define allowlisted versioned public index mappings and exact store scope. (pending)
- [ ] Implement event-driven indexing/deletion, reconciliation, rebuild and stale-event protection. (pending)
- [ ] Provide safe public media pipeline and verify private evidence cannot enter public indexing/CDN. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### D-04

**Store conversations, policy versions and seller control**

Repositories: backend, frontend. Requirements: BUY-04, NEG-*, MER-06.

Scenarios: PP-12, PP-13, PP-14, PP-27, PP-28.

Next action: Persist ongoing buyer/store relationships with separate negotiations and attributable facts.

Acceptance:

- [ ] Persist ongoing buyer/store relationships with separate negotiations and attributable facts. (pending)
- [ ] Implement versioned merchant defaults, policy overrides and controller epochs. (pending)
- [ ] Define confirmed seller exceptions, review consent, pause/manual control and guarded resumption. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### P-01

**Authoritative negotiation decision engine**

Repositories: backend. Requirements: NEG-*, CAT-03, AUTH-*.

Scenarios: PP-02, PP-03, PP-04, PP-05, PP-06, PP-07, PP-08, PP-30, PP-31.

Next action: Implement contextual policy evaluation independent of the language provider.

Acceptance:

- [ ] Implement contextual policy evaluation independent of the language provider. (pending)
- [ ] Validate intent/exception screening, private boundaries and purposeful concessions. (pending)
- [ ] Map applicable PP scenarios to deterministic and property/negative checks. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### P-03

**Versioned offers, summary acceptance and conversation cards**

Repositories: backend, frontend. Requirements: NEG-*, ORD-02, ORD-03, ORD-04, ORD-05.

Scenarios: PP-15, PP-16, PP-17, PP-18, PP-19, PP-20, PP-21, PP-22, PP-32.

Next action: Persist immutable scoped offers with 24-hour validity and explicit summary acceptance.

Acceptance:

- [ ] Persist immutable scoped offers with 24-hour validity and explicit summary acceptance. (pending)
- [ ] Implement seller exception/approval and clear expiry/stale state in the UI. (pending)
- [ ] Verify duplicate acceptance, takeover races and no agreement from ambiguous text. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### P-02

**Conversation model orchestration**

Repositories: backend, frontend. Requirements: NEG-*, BUY-04, SEC-*, OBS-*.

Scenarios: PP-03, PP-04, PP-08, PP-12, PP-13, PP-14, PP-27, PP-28, PP-29, PP-30, PP-31.

Next action: Add a selected model adapter with store-scoped context and structured interpretation.

Acceptance:

- [ ] Add a selected model adapter with store-scoped context and structured interpretation. (pending)
- [ ] Generate buyer-safe explanations only from authorized outputs; clarify uncertainty. (pending)
- [ ] Test prompt injection, authority leakage, handoff races, timeout/cost bounds and fallback. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### C-01

**Durable multi-store cart and single-store checkout**

Repositories: backend, frontend. Requirements: ORD-*, BUY-*, FUL-03.

Scenarios: MP-06, PP-19.

Next action: Group persistent cart items by store and preserve verified guest linking.

Acceptance:

- [ ] Group persistent cart items by store and preserve verified guest linking. (pending)
- [ ] Create one-store checkout with immutable item/quantity/terms snapshots. (pending)
- [ ] Validate server-side prices/identity/availability; leave other stores in the cart. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### C-02

**Reservation and stock/payment race protocol**

Repositories: backend. Requirements: ORD-*, PAY-*, CAT-08.

Scenarios: PP-23, PP-24, PP-25, PP-26.

Next action: Implement merchant stock policy, reservation consumption/expiry and explicit payment uncertainty states.

Acceptance:

- [ ] Implement merchant stock policy, reservation consumption/expiry and explicit payment uncertainty states. (pending)
- [ ] Apply the validated provider protocol without silently reserving under payment-secures-stock policy. (pending)
- [ ] Demonstrate last-unit concurrency, retries, out-of-order confirmation and required refund/recovery path. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### T-01

**Item allocations, immutable ledger and reconciliation**

Repositories: backend. Requirements: PAY-*, DSP-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Implement exact item/quantity allocations, balanced journals and deterministic charges/fee distribution.

Acceptance:

- [ ] Implement exact item/quantity allocations, balanced journals and deterministic charges/fee distribution. (pending)
- [ ] Separate held/disputed/available/processing amounts and reconcile provider operations. (pending)
- [ ] Verify conservation, partial quantities, rollback and duplicate event processing. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### T-02

**Delivery, pickup and verified handover**

Repositories: backend, frontend. Requirements: FUL-*, PAY-02, PAY-04.

Scenarios: MP-07, MP-08, MP-10.

Next action: Implement merchant/provider fulfilment choices and verified quotes/serviceability.

Acceptance:

- [ ] Implement merchant/provider fulfilment choices and verified quotes/serviceability. (pending)
- [ ] Enforce dispatch/ready/pickup deadlines, explicit extensions and secure buyer-held handover proofs. (pending)
- [ ] Deliver truthful tracking and verified item/shipment linkage. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### T-03

**Item proceeds release and seller payouts**

Repositories: backend. Requirements: PAY-*, MER-03.

Scenarios: MP-10, MP-11, MP-15.

Next action: Implement receipt confirmation and guarded three-day automatic release.

Acceptance:

- [ ] Implement receipt confirmation and guarded three-day automatic release. (pending)
- [ ] Enforce KYC/bank eligibility and atomic earmarking of requested available payout amounts. (pending)
- [ ] Demonstrate provider timeout lookup, idempotency, reversal/failure and reconciliation. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### T-04

**Cancellation, item disputes and human decisions**

Repositories: backend, frontend. Requirements: CAN-*, DSP-*.

Scenarios: MP-09, MP-11, MP-12, MP-13.

Next action: Implement cancel-now/wait paths and paused dispatch with explicit revised-deal acceptance.

Acceptance:

- [ ] Implement cancel-now/wait paths and paused dispatch with explicit revised-deal acceptance. (pending)
- [ ] Hold disputed quantities, record human decisions and enforce escalation/review clocks. (pending)
- [ ] Test release/cancel/dispatch races and new evidence before money moves. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### T-05

**Returns and bank refunds**

Repositories: backend, frontend. Requirements: DSP-*, PAY-*.

Scenarios: MP-14.

Next action: Implement return/waiver evidence, seller confirmation and three-day return deadline.

Acceptance:

- [ ] Implement return/waiver evidence, seller confirmation and three-day return deadline. (pending)
- [ ] Collect verified bank details securely and instruct eligible partner refunds. (pending)
- [ ] Verify food policy, delivery/fee allocation, partial quantities and uncertain operation recovery. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### E-01

**Marketplace feed and exclusive storefront experience**

Repositories: backend, frontend. Requirements: STO-*, DIS-*, WEB-*.

Scenarios: MP-02, MP-03, MP-17, MP-18.

Next action: Implement product feed, explicit store/marketplace navigation and scoped search/filters.

Acceptance:

- [ ] Implement product feed, explicit store/marketplace navigation and scoped search/filters. (pending)
- [ ] Support optional interests/location and personalized projections using allowed signals. (pending)
- [ ] Verify no silent scope widening and no cross-store private history in ranking. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### E-02

**Likes, private saves and verified review threads**

Repositories: backend, frontend. Requirements: DIS-04, REV-*.

Scenarios: MP-16.

Next action: Implement counted likes, private saves and verified product/store reviews.

Acceptance:

- [ ] Implement counted likes, private saves and verified product/store reviews. (pending)
- [ ] Preserve original reviews with merchant replies and buyer follow-ups. (pending)
- [ ] Add resolution-first prompts, moderation and abuse checks without blocking honest feedback. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### E-03

**Merchant operational workspace**

Repositories: backend, frontend. Requirements: MER-*, PAY-*, FUL-*, OBS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Integrate decisions needed, fulfilment, PricePal activity, stock, proceeds and payouts.

Acceptance:

- [ ] Integrate decisions needed, fulfilment, PricePal activity, stock, proceeds and payouts. (pending)
- [ ] Show presence, deadlines and held/available/processing amounts accurately. (pending)
- [ ] Verify owner-only access and trusted read-model financial totals. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### E-04

**Human support workspace**

Repositories: backend, frontend. Requirements: DSP-*, SEC-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Implement scoped case/evidence access and accountable support resolution/review controls.

Acceptance:

- [ ] Implement scoped case/evidence access and accountable support resolution/review controls. (pending)
- [ ] Apply strong privileged authentication and required audit separation. (pending)
- [ ] Exercise real support runbooks with synthetic cases. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### E-05

**In-app, push and email notification foundation**

Repositories: backend, frontend. Requirements: NTF-*, OBS-*, CFG-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Implement channel adapters, preferences, consent/subscriptions and recipient-safe events.

Acceptance:

- [ ] Implement channel adapters, preferences, consent/subscriptions and recipient-safe events. (pending)
- [ ] Verify retry/deduplication, deep links and truthful channel outcomes. (pending)
- [ ] Provide reusable deadline/reminder notification contracts for domain integrations. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### E-06

**Frontend performance, media caching and SEO acceptance**

Repositories: backend, frontend. Requirements: WEB-*, STO-*, SEC-*, OBS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Verify optimized media, public rendering/metadata/sitemaps and bounded feed loading.

Acceptance:

- [ ] Verify optimized media, public rendering/metadata/sitemaps and bounded feed loading. (pending)
- [ ] Enforce private/personalized cache boundaries and timely public invalidation. (pending)
- [ ] Measure representative browser journeys and accessibility; do not imply full-journey speed from one page. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### E-07

**Workflow notifications, observability and runbook integration**

Repositories: backend, frontend. Requirements: NTF-*, OBS-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Complete all workflow event/trace/metric/audit and notification contracts.

Acceptance:

- [ ] Complete all workflow event/trace/metric/audit and notification contracts. (pending)
- [ ] Verify deadline reminders, export outage, dashboards, actual alerts and owning runbooks. (pending)
- [ ] Validate business privacy and event idempotency across full flows. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### R-01

**Critical browser/integration and invariant acceptance**

Repositories: backend, frontend. Requirements: TST-*, AUTH-*, SEC-*, OPS-*.

Scenarios: MP-*, PP-*.

Next action: Execute product/PP scenarios, negative access and all financial/stock invariants against exact release candidate.

Acceptance:

- [ ] Execute product/PP scenarios, negative access and all financial/stock invariants against exact release candidate. (pending)
- [ ] Attach revision, environment, commands/results and explicit remaining gaps. (pending)
- [ ] Verify real partner sandbox/contract behaviour separately from stubs. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### R-02

**Capacity, failure and sustained-load verification**

Repositories: backend, frontend. Requirements: TST-*, OBS-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Measure agreed load/SLOs, connection/concurrency limits and queue isolation.

Acceptance:

- [ ] Measure agreed load/SLOs, connection/concurrency limits and queue isolation. (pending)
- [ ] Demonstrate dependency outages, worker restarts, reindexing and missed-message recovery. (pending)
- [ ] Record capacity, costs and remaining operational risks. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### R-03

**Security assessment and remediation**

Repositories: backend, frontend. Requirements: SEC-*, AUTH-*, TST-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Complete scoped security baseline and independent assessment of release candidate.

Acceptance:

- [ ] Complete scoped security baseline and independent assessment of release candidate. (pending)
- [ ] Retest consequential fixes and disposition findings under launch rules. (pending)
- [ ] Verify no private fields/credentials reach buyer/cache/search/telemetry. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### R-04

**Restore, migration/rollback and incident rehearsals**

Repositories: backend, frontend. Requirements: OPS-*, TST-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Restore a backup and validate data, jobs and external-operation reconciliation.

Acceptance:

- [ ] Restore a backup and validate data, jobs and external-operation reconciliation. (pending)
- [ ] Rehearse migration compatibility, staged rollout/rollback and emergency controls. (pending)
- [ ] Demonstrate incident alert routing and support/engineering response ownership. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

### R-05

**Launch evidence review and release decision**

Repositories: backend, frontend. Requirements: OPS-*, SEC-*, TST-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Complete G-01–G-08 with accountable owners and current evidence.

Acceptance:

- [ ] Complete G-01–G-08 with accountable owners and current evidence. (pending)
- [ ] Validate financial/delivery arrangements, policies, support coverage and reviewed residual risks. (pending)
- [ ] Record separate production release approval; tracker completion alone does not authorize launch. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: None recorded.
Evidence: None recorded.

## Release gates

See [readiness contract](../readiness/contract-v0.2.0.md). All gates remain independently accountable; an engineering task count cannot authorize production.

| Gate | State | Owner | Evidence |
| --- | --- | --- | --- |
| G-01 | pending | Unassigned | None |
| G-02 | pending | Unassigned | None |
| G-03 | pending | Unassigned | None |
| G-04 | pending | Unassigned | None |
| G-05 | pending | Unassigned | None |
| G-06 | pending | Unassigned | None |
| G-07 | pending | Unassigned | None |
| G-08 | pending | Unassigned | None |

## Updating progress

Edit `tracking/work-items.json`, add real acceptance/evidence records, then run:

```sh
.venv/bin/python scripts/update_implementation_tracker.py --write
.venv/bin/python scripts/update_implementation_tracker.py --check
```

Run these from the backend repository. Verified status requires an owner, implementation references, completed prerequisites/decisions and passing evidence for every acceptance item. Never put secrets, raw chat/bank details or unrestricted security reports in tracker records.

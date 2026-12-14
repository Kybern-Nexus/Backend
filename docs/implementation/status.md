# MartsPlaza implementation status

> Generated from tracking/work-items.json. Update the source and regenerate; do not edit this dashboard by hand.

Snapshot updated: 2026-12-14. Plan: 0.3.0. Current focus: **R-01 — Critical browser/integration and invariant acceptance**.

**15 of 32 new-baseline tasks verified.** This counts verified tasks, not feature completeness or launch approval. Historical baseline checks are recorded separately.

No code scan, provider call, test execution or deployment is performed by this generator. A referenced report must be reviewed; structural validation cannot prove that its claims are true.

## What comes next

Needs E-07; Resolve DEC-03.

Eligible seller claim now measured as pending OPENED/CLAIMED with zero available cash, not immediate release (E-T03-CLAIM-20261211). Actual callback, buyer notice and next-day automatic release remain pending; retain the current journal and use read-only observations. Database activity optimization implemented locally: bounded per-lane/search/deadline idle backoff, sixty-second database aggregates, single-owner browser badge polling, fresh query defaults and outage backoff, non-overlapping payment sync (E-R01-POLLING-20261208). Deploy and measure query volume/CU-hours; polling still prevents scale-to-zero. Owner confirms both deployed release recoveries: Shea & Bloom resolved/booked; Kainos resolved/already_booked with legacy_operation_linked=true (E-T03-014). Refresh merchant payout status, then verify a post-recovery payout request and bank receipt; no additional bank/KYC step is indicated. CI migration-isolation regression fixed and locally verified (E-R01-CI-20261208): 14 checks pass; await the next full CI broker-shard run. Release-review recovery has local regression and owner-reported deployed-account evidence (E-T03-013/014); post-recovery payout acceptance remains pending. Waitlist import/reconciliation, safe source storage/auth and truthful pending-rebate UI locally verified (E-T03-012). Deploy c01w20261207 and updated waitlist/backend/frontend, then validate/import the private EC2 snapshot per runbook. Live rebate transfers remain blocked on company-wallet funding contract; provider release-notification and physical delivery acceptance remain separate. Earlier packing and signed sandbox intake evidence is retained. Git history remains unchanged.

See [incoming review issues 1–8](upstream-review-status.md) for scoped fixes and remaining acceptance.

F-01 → F-02 → F-06 → F-03 → F-04 → F-05 → D-01 → D-02 → D-03 → D-04 → P-01 → P-03 → P-02 → C-01 → C-02 → T-01 → T-02 → T-03 → T-04 → T-05 → E-01 → E-04 → E-02 → E-03 → E-05 → E-06 → E-07 → R-01 → R-02 → R-03 → R-04 → R-05

The line above is one valid topological order, not a mandatory serial schedule. Ready work can proceed when its own dependencies/decisions are satisfied. Phase groups are for readability; notification foundations can begin before all transactional features finish.

## Current state counts

| State | Tasks |
| --- | --- |
| planned | 1 |
| in_progress | 6 |
| blocked | 0 |
| implemented | 10 |
| verified | 15 |
| deferred | 0 |

`planned`: not started under this baseline. `in_progress`: active work or acceptance. `blocked`: an explicit obstacle remains. `implemented`: scoped code exists; full acceptance is incomplete. `verified`: recorded scope and prerequisites have passing evidence. `deferred`: explicitly postponed and cannot unblock dependants. None of these states alone authorizes launch.

## Historically verified development baseline

| Record | Evidence | What it does not establish |
| --- | --- | --- |
| B-01 — Local PostgreSQL/Redis and API baseline | [Historical report](../maintenance/dependencies-2026-10-19.md) | Prior local startup/migration checks; not the new Compose/worker/search stack. |
| B-02 — Backend direct database access and stable runtimes | [Historical report](../maintenance/dependencies-2026-10-19.md) | 13 focused checks and dependency upgrade recorded; not the future domain, ledger or browser-cookie implementation. |
| B-03 — Frontend dependency/build baseline | [Historical report](../maintenance/dependencies-2026-10-19.md) | Historical 19 October baseline: type/build/startup passed with then-open lint, coverage and tooling findings. Current clean lint/audits, browser tests and hosted deployment are recorded under R-03; this old report does not establish them. |

## 1. Engineering foundations

Isolated, configured, observable API-to-worker flow survives retries and restarts.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [F-01 — Baseline and CI/security triage](#f-01) | verified | Codex (engineering implementer) | Verified |
| [F-02 — Validated configuration and provider boundaries](#f-02) | verified | Codex (engineering implementer) | Verified |
| [F-06 — Isolated tests and threat-model foundation](#f-06) | verified | Codex (engineering implementer) | Verified |
| [F-03 — Pinned development Compose stack](#f-03) | verified | Codex (engineering implementer) | Verified |
| [F-04 — Durable outbox, queues and deadline skeleton](#f-04) | verified | Codex (engineering implementer) | Verified |
| [F-05 — OpenTelemetry and diagnostics foundation](#f-05) | verified | Codex (engineering implementer) | Verified |

## 2. Identity, stores and catalog

A merchant owns one store and manages accurate variant/unit stock; a guest can become a securely authenticated buyer.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [D-01 — HTTP-only identity, guest continuity and store ownership](#d-01) | verified | Codex (engineering implementer) | Verified |
| [D-02 — Variants, units and inventory movements](#d-02) | verified | Codex (engineering implementer) | Verified |
| [D-03 — Elasticsearch projections and public media](#d-03) | verified | Codex (engineering implementer) | Verified |
| [D-04 — Store conversations, policy versions and seller control](#d-04) | verified | Codex (engineering implementer) | Verified |

## 3. Marts and agreements

Store-scoped conversational bargaining produces only authorized, versioned offers and explicit agreements.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [P-01 — Authoritative negotiation decision engine](#p-01) | verified | Codex (engineering implementer) | Verified |
| [P-03 — Versioned offers, summary acceptance and conversation cards](#p-03) | verified | Codex (engineering implementer) | Verified |
| [P-02 — Conversation model orchestration](#p-02) | verified | Codex (engineering implementer) | Verified |

## 4. Checkout and payment coordination

One-store checkout preserves terms and uses a confirmed race-safe stock/payment protocol.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [C-01 — Durable multi-store cart and single-store checkout](#c-01) | verified | Codex | Verified |
| [C-02 — Reservation and stock/payment race protocol](#c-02) | in_progress | Codex | Ready to start / continue |

## 5. Fulfilment, proceeds and after-sales

Item-level holds, handover, disputes, refunds and eligible payouts follow verified partner rules.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [T-01 — Item allocations, immutable ledger and reconciliation](#t-01) | implemented | Codex | Needs C-02 |
| [T-02 — Delivery, pickup and verified handover](#t-02) | in_progress | Codex | Resolve DEC-03, DEC-06 |
| [T-03 — Item proceeds release and seller payouts](#t-03) | implemented | Codex | Needs T-01, T-02; Resolve DEC-06 |
| [T-04 — Cancellation, item disputes and human decisions](#t-04) | implemented | Codex | Needs T-01, T-02; Resolve DEC-06, DEC-07 |
| [T-05 — Returns, buyer-wallet refunds and withdrawals](#t-05) | implemented | Codex | Needs T-04, T-03; Resolve DEC-06 |

## 6. Complete marketplace experience

Discovery, storefronts, reviews, merchant/support workspaces and launch notification channels work together.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [E-01 — Marketplace feed and exclusive storefront experience](#e-01) | verified | Codex | Verified |
| [E-02 — Likes, private saves and verified review threads](#e-02) | implemented | Codex | Needs T-02, T-04, E-04; Resolve DEC-06, DEC-07 |
| [E-03 — Merchant operational workspace](#e-03) | implemented | Codex | Needs T-03, T-04, T-05 |
| [E-04 — Human support workspace](#e-04) | implemented | Codex | Needs T-04, T-05; Resolve DEC-07 |
| [E-05 — In-app, push and email notification foundation](#e-05) | implemented | engineering | Resolve DEC-10 |
| [E-06 — Frontend performance, media caching and SEO acceptance](#e-06) | implemented | engineering | Needs E-02, C-02; Resolve DEC-11 |
| [E-07 — Workflow notifications, observability and runbook integration](#e-07) | implemented | engineering | Needs E-03, E-04, E-05, E-06, T-05; Resolve DEC-07 |

## 7. Release evidence and operational readiness

G-01–G-08 have accountable, current evidence before production launch.

| Task | State | Owner | Prerequisites / readiness |
| --- | --- | --- | --- |
| [R-01 — Critical browser/integration and invariant acceptance](#r-01) | in_progress | engineering | Needs E-07; Resolve DEC-03 |
| [R-02 — Capacity, failure and sustained-load verification](#r-02) | in_progress | Codex (engineering implementer) | Needs R-01; Resolve DEC-07 |
| [R-03 — Security assessment and remediation](#r-03) | in_progress | Codex (engineering implementer) | Needs R-01; Resolve DEC-07 |
| [R-04 — Restore, migration/rollback and incident rehearsals](#r-04) | in_progress | Codex | Needs R-01; Resolve DEC-07 |
| [R-05 — Launch evidence review and release decision](#r-05) | planned | Unassigned (engineering) | Needs R-02, R-03, R-04; Resolve DEC-03, DEC-07 |

## Decision register

Resolve engineering details within the affected slice. Product, financial or legal changes need the appropriate accountable decision; no provider capability is assumed.

| Decision | State / owner | Required resolution | Directly gates |
| --- | --- | --- | --- |
| DEC-01 — Financial partner custody, stock/payment protocol and operation capabilities | resolved / Product owner (meeting confirmations and explicit policy approvals, recorded 2026-11-26) | Owner-reported Payluk meeting answers recorded 26 November resolve custody/capability choice: Payluk holds money; buyer confirmation or seller-requested Payluk notification/24-hour process releases undisputed funds; item disputes/splitting need no new escrow; refunds go to buyer wallets; wallet transfers support any amount, bank payout minimum is ₦1,000; failed payout fees reverse. Bank-only eligibility remains approved. MartsPlaza owns waiver, post-release refund funding and idempotency. No extra requirements reported. This is provider/product decision acceptance, not completed revised runtime or legal/operational certification. | C-02, T-01, T-03, T-04, T-05, R-01, R-05 |
| DEC-02 — Exact catalog money and quantity representation | resolved / Codex (engineering implementer) | NGN integer kobo (BIGINT, bounded to exact browser JSON integer range), NUMERIC(24,6) quantities/conversions capped at 10^12, no float/truncated conversion, rational half-up asking-line and ceiling private-floor rounding. Product price basis is explicit and custom measures require merchant facts. Financial allocations are separated into open DEC-12. | D-02, C-01, C-02, T-01, T-05 |
| DEC-03 — Nationwide Nigerian delivery and handover/return evidence | open / Unassigned (product/provider) | Owner confirmed Test Webhook URL saved; actual provider-origin signed sandbox intake passed 6 December (E-T02-021), superseding the earlier missing-signature blocker for this run. Confirm deployed known-order callback/read/receipt flow and physical/live nationwide pickup, waybill and delivery. Rider OTP/POD is deferred with interim explicit buyer receipt policy approved. Remaining processed/collected/partial stop/return costs and actual shipping-charge refund acceptance require provider/operational evidence; fixed buyer fees remain protected. | T-02, R-01, R-05 |
| DEC-04 — Conversation model adapter and evaluation | resolved / Codex (engineering selection delegated by user) | Start with stable Gemini 3.1 Flash-Lite behind provider-neutral structured extraction: free-tier synthetic development and paid-tier customer conversations with documented data-use terms. Engine retains pricing authority; bounded invocation/cost controls and evaluation precede activation. See docs/pricepal/conversation-model-v0.1.0.md. | P-02 |
| DEC-05 — Negotiation policy details and seller-offer confirmation | resolved / Codex (engineering implementer within approved product authority) | D-04 defines immutable defaults/product overrides, scoped consent and explicit seller confirmation, controller epochs/tokens and guarded 10-minute handback. Conversation text and speaker-confirmed facts confer no pricing authority; no automatic below-minimum range is invented. Numerical concession/intent and engine-level small-gap tuning remain explicitly open as DEC-13 for P-01. See docs/conversations/store-context-and-control-v0.1.0.md. | D-04, P-01 |
| DEC-06 — Deadline notices, return/food and review semantics | open / Unassigned (product/engineering) | The remaining decision is separate partial-shipment/collection codes and confirmation windows. Existing whole-order pickup uses elapsed 24-hour days, buyer acknowledgment of readiness and exact item links; pickup is restricted to listed hours under DEC-14. Return/food and verified-review policies already have owner-approved T-05/E-02 implementation/evidence; do not reopen those settled policies as unmade decisions. | T-02, T-03, T-04, T-05, E-02 |
| DEC-07 — SLOs, security scope and operational owners | open / Unassigned (product/operations/security) | Owner selected proposed recovery planning targets on 2026-12-02: at most 15 minutes data loss (RPO), one-hour service recovery (RTO). Verify these with managed backup/PITR, full reconciliation/restore timings and realistic volume; not yet demonstrated production guarantees. Actual operational/security owners, workload/SLOs, independent assessment and release responsibilities remain open. Existing approved staff access policy remains unchanged. | T-04, E-02, E-04, E-07, R-02, R-03, R-04, R-05 |
| DEC-08 — Commercial fees and refund/cancellation adjustments | resolved / Product owner (meeting confirmations and explicit policy approvals, recorded 2026-11-26) | Owner approves the existing 5% pre-promotion/ex-delivery commission and eligible 30-day waiver, with actual processing fee charged at payment/non-refundable and withdrawal fees/VAT at payout. Actually collected post-delivery company commission is retained on voluntary and seller-fault refunds; for seller fault the seller covers retained charges and the buyer receives full approved entitlement. Refund allocated delivery before dispatch. Refund funding/waiver execution belongs to MartsPlaza. Preserve prior immutable paid terms and version new disclosures; approval does not itself move money. | T-01, T-05, R-05 |
| DEC-09 — Browser session topology and lifecycle | resolved / Codex (engineering implementer) | Same-origin Next API proxy; PostgreSQL-authoritative HTTP-only access/refresh cookies, 15-minute access, seven-day rolling refresh/idle, 30-day absolute lifetime; exact-origin synchronizer CSRF, strict replay-family revocation and Web Locks multi-tab coordination. Coordinated local backend/frontend cutover verified; no legacy bearer fallback. | D-01 |
| DEC-10 — Notification provider and push delivery | open / Unassigned (engineering/operations) | 2026-11-06: User approved standard browser Web Push and configurable SMTP, with Mailpit locally. Production SMTP sender/domain and VAPID credentials plus operational delivery acceptance remain outstanding. | E-05 |
| DEC-11 — CDN/hosting integration and performance budgets | open / Unassigned (engineering/operations) | Apply docs/implementation/web-performance-seo.md production checklist: select/configure domain/CDN/hosting, verify real cache HIT/expiry/purge and deployed p75 LCP/INP/CLS plus capacity. Local application evidence is E-E06-003; it does not resolve production acceptance. | E-06 |
| DEC-12 — Financial item/quantity allocation and rounding rules | resolved / Product owner (meeting confirmations and explicit policy approvals, recorded 2026-11-26) | Existing owner-approved exact item/quantity allocation, proportional discounts/delivery, pre-promotion commission and deterministic kobo rounding remain. The 26 November answers settle the retained-charge cost bearer, any-amount wallet supplement capability and single-escrow item-dispute capability; MartsPlaza must map, fund and verify the resulting operations. Standard-escrow and bank minima remain distinct. No generic unanswered-provider-composition decision is retained as a substitute for application implementation. | C-01, C-02, T-01, T-05 |
| DEC-13 — Numerical concession curves, small-gap limits and credible-intent scoring | resolved / Codex (engineering implementer within merchant price/consent boundaries) | pricepal-v1 defines integer headroom targets by style/ranked priorities, high-water 1%-asking movement screening, 5% platform cap intersected with merchant zero-default range, and selection/readiness/explicit wait screening that permits first-time buyers. No learned permission or unverified history inputs. Numerical defaults and remaining contextual adapters are documented in docs/pricepal/decision-engine-v0.1.0.md. | P-01 |
| DEC-14 — Physical pickup outside listed opening hours | resolved / Product owner (explicit answer, 2026-11-09) | Always restrict pickup to listed opening hours. No merchant-approved after-hours exception. Server-clock checks deny pickup codes and handover outside current listed hours; missing hours fail closed. Online sales and delivery remain separate. | R-01 |

## Task scope and evidence

Requirement references below are planned coverage, not automatic proof that a requirement is complete. Every acceptance criterion needs its own passing evidence before verification. Shared security/telemetry work still belongs to each relevant slice.

### F-01

**Baseline and CI/security triage**

Repositories: backend, frontend. Requirements: TST-*, SEC-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Preserve the verified triage baseline. Current CI/secret/dependency gates are under R-03; historical artifact exposure or credential revocation is not established by a clean source scan.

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

Next action: Preserve validated provider/configuration boundaries; use the shared test/live integration standard for new providers. No foundation implementation remains in this slice.

Acceptance:

- [x] Define typed public/private settings and capability-oriented adapter contracts. (passed)
- [x] Verify missing/invalid settings fail safely; secrets are redacted. (passed)
- [x] Keep endpoints, queues, indexes, buckets, TLS and retry settings outside business policy. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/infrastructure/settings.py, api/infrastructure/clients.py, api/infrastructure/contracts.py, api/v1/utils/config.py, verification/test_settings.py, docs/configuration/reference.md
Evidence: E-F-02-001

### F-06

**Isolated tests and threat-model foundation**

Repositories: backend, frontend. Requirements: TST-*, SEC-*, AUTH-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Maintain isolated synthetic-provider fixtures and authorization/failure coverage as features change. No foundation implementation remains; release acceptance is tracked under R-01–R-05.

Acceptance:

- [x] Establish synthetic PostgreSQL/Redis fixtures, controlled clocks and environment guards. (passed)
- [x] Add frontend/browser test harness and negative authorization/security fixtures. (passed)
- [x] Record initial threat model and selected verification baseline. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: verification/conftest.py, verification/isolation.py, verification/test_isolation.py, verification/test_local_database.py, scripts/run_verification.py, frontend:playwright.config.ts, frontend:e2e/, docs/security/threat-model-v0.1.0.md, docs/security/browser-auth-v0.2.0.md, docs/implementation/testing.md
Evidence: E-F-06-001

### F-03

**Pinned development Compose stack**

Repositories: backend, frontend. Requirements: CFG-*, OBS-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Preserve user-configured host ports, persistent data and service budgets. Current deployment/operational acceptance belongs to R-02–R-04, not a restart of this completed Compose slice.

Acceptance:

- [x] Pin compatible RabbitMQ/Celery, Elasticsearch, Redis, PostgreSQL, API/worker/frontend and observability components. (passed)
- [x] Provide profiles, persistent volumes, health checks and private administrative access. (passed)
- [x] Measure startup and resource budgets against 8 GiB; verify local-to-managed endpoint configuration. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: compose.dev.yaml, compose.cloud.yaml, Dockerfile, frontend:Dockerfile, api/infrastructure/worker.py, ops/observability/, ops/verify_dev_stack.py, ops/repack_vfs_image.py, scripts/init_compose.py, verification/test_compose.py, docs/development/compose.md
Evidence: E-F-03-001

### F-04

**Durable outbox, queues and deadline skeleton**

Repositories: backend. Requirements: OBS-*, TST-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Maintain outbox/inbox, idempotency and deadline recovery invariants for current domain adapters. Local skeleton work is complete; actual provider lifecycle and managed failover acceptance remain with the owning release tasks.

Acceptance:

- [x] Implement atomic domain/outbox writes and confirmed RabbitMQ publication. (passed)
- [x] Demonstrate idempotent Celery handling, bounded retries, failure/DLQ visibility and audited replay. (passed)
- [x] Recover persisted deadlines and unconfirmed publications after crashes. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/infrastructure/jobs/, api/infrastructure/worker.py, api/v1/database/migrations/versions/c42d7e108fa3_durable_execution.py, compose.dev.yaml, verification/test_durable_jobs.py, verification/test_broker_delivery.py, verification/test_job_envelope.py, scripts/run_local_broker_verification.py, docs/implementation/durable-execution.md
Evidence: E-F-04-001

### F-05

**OpenTelemetry and diagnostics foundation**

Repositories: backend, frontend. Requirements: OBS-*, SEC-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Maintain safe application telemetry and diagnostic privacy. Workflow integration is implemented under E-07; actual paging receivers, SLO owners and deployed collector acceptance remain release checks.

Acceptance:

- [x] Trace a synthetic API/outbox/broker/worker command with safe correlated logs. (passed)
- [x] Expose bounded metrics and validate sensitive-field filtering. (passed)
- [x] Demonstrate Collector/export outage does not break business/audit durability. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/infrastructure/telemetry.py, api/infrastructure/diagnostics.py, api/infrastructure/jobs/, api/infrastructure/worker.py, api/v1/database/migrations/versions/d53e8f2190b4_work_trace_context.py, ops/observability/, scripts/verify_local_observability.py, verification/test_telemetry.py, verification/test_diagnostics.py, docs/implementation/observability.md
Evidence: E-F-05-001

### D-01

**HTTP-only identity, guest continuity and store ownership**

Repositories: backend, frontend. Requirements: AUTH-*, BUY-*, MER-*, STO-*.

Scenarios: MP-01, MP-02, MP-03.

Next action: Local prerequisite verification restored after R01-F01 guest negotiation/claim repair and relevant backend/browser regressions. Retain existing module acceptance evidence. Track live providers, actual-model quality, manual accessibility/device and production operational acceptance separately under R-01.

Acceptance:

- [x] Implement server-validated HTTP-only browser sessions and CSRF protections with explicit lifecycle/cutover. (passed)
- [x] Verify OAuth/guest linking, revocation, SSR/realtime and removal of localStorage bearer credentials. (passed)
- [x] Enforce one owner-only store with public identity, presence/hours and verification state contracts. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/infrastructure/identity/, api/v1/database/migrations/versions/, api/v1/app/store/, verification/test_browser_sessions.py, verification/test_identity_http.py, scripts/browser_verification.py, docs/implementation/browser-sessions.md, Frontend: config/axiosConfig.ts, app/api/v1/[...path]/route.ts, lib/server/backend.ts, app/(seller)/layout.tsx, e2e/identity.spec.ts, api/modules/conversations/participants.py, api/modules/conversations/guest_http.py, verification/test_guest_conversations.py, docs/implementation/guest-conversations.md
Evidence: E-D-01-001, E-D-01-002, E-D-01-003, E-D-01-004, E-D-01-005, E-D-01-006

### D-02

**Variants, units and inventory movements**

Repositories: backend, frontend. Requirements: CAT-*, NEG-03, ORD-06.

Scenarios: PP-01, MP-04, MP-05.

Next action: Seller listing usability update verified locally: server-generated optional product codes, progressively disclosed variations, saved attributes/price/minimum preservation, and reservation-safe audited available-quantity corrections. Evidence: docs/implementation/evidence/seller-listing-usability-2026-12-07.md. Final first-time-seller physical-device walkthrough remains a product validation follow-up; live-provider/release acceptance stays under R-01.

Acceptance:

- [x] Define variant/unit schemas, exact shared-stock conversions and effective private minimum validation. (passed)
- [x] Implement publication, stock movements and external-sale history with authorization. (passed)
- [x] Verify fractional quantities, concurrent updates and unavailable variants. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/catalog/, docs/catalog/precision-and-inventory-v0.1.0.md, verification/test_catalog.py, Frontend: components/inventory/workspace.tsx, app/(seller)/inventory/page.tsx
Evidence: E-D-02-001, E-D-02-002

### D-03

**Elasticsearch projections and public media**

Repositories: backend, frontend. Requirements: DIS-*, STO-*, WEB-*, CAT-*.

Scenarios: MP-02, MP-17.

Next action: Local prerequisite verification restored after R01-F01 guest negotiation/claim repair and relevant backend/browser regressions. Retain existing module acceptance evidence. Track live providers, actual-model quality, manual accessibility/device and production operational acceptance separately under R-01.

Acceptance:

- [x] Define allowlisted versioned public index mappings and exact store scope. (passed)
- [x] Implement event-driven indexing/deletion, reconciliation, rebuild and stale-event protection. (passed)
- [x] Provide safe public media pipeline and verify private evidence cannot enter public indexing/CDN. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/search, api/modules/media, api/v1/database/migrations/versions/d03a742c81ef_search_media.py, compose.dev.yaml, ops/verify_d03_flow.py, ../Frontend/app/explore/page.tsx, ../Frontend/components/media/product-image.tsx, ../Frontend/components/inventory/workspace.tsx, docs/search/projections-and-media-v0.1.0.md
Evidence: E-D-03-001

### D-04

**Store conversations, policy versions and seller control**

Repositories: backend, frontend. Requirements: BUY-04, NEG-*, MER-06.

Scenarios: PP-12, PP-13, PP-14, PP-27, PP-28.

Next action: Local prerequisite verification restored after R01-F01 guest negotiation/claim repair and relevant backend/browser regressions. Retain existing module acceptance evidence. Track live providers, actual-model quality, manual accessibility/device and production operational acceptance separately under R-01.

Acceptance:

- [x] Persist ongoing buyer/store relationships with separate negotiations and attributable facts. (passed)
- [x] Implement versioned merchant defaults, policy overrides and controller epochs. (passed)
- [x] Define confirmed seller exceptions, review consent, pause/manual control and guarded resumption. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/conversations/, api/v1/database/migrations/versions/d04b832e91fa_conversations.py, api/v1/database/registry.py, ../Frontend/components/conversations/, ../Frontend/app/messages/page.tsx, ../Frontend/app/(seller)/conversations/page.tsx, ../Frontend/app/(seller)/selling-preferences/page.tsx, docs/conversations/store-context-and-control-v0.1.0.md
Evidence: E-D-04-001, E-D-04-002

### P-01

**Authoritative negotiation decision engine**

Repositories: backend. Requirements: NEG-*, CAT-03, AUTH-*.

Scenarios: PP-02, PP-03, PP-04, PP-05, PP-06, PP-07, PP-08, PP-30, PP-31.

Next action: Local prerequisite verification restored after R01-F01 guest negotiation/claim repair and relevant backend/browser regressions. Retain existing module acceptance evidence. Track live providers, actual-model quality, manual accessibility/device and production operational acceptance separately under R-01.

Acceptance:

- [x] Implement contextual policy evaluation independent of the language provider. (passed)
- [x] Validate intent/exception screening, private boundaries and purposeful concessions. (passed)
- [x] Map applicable PP scenarios to deterministic and property/negative checks. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/pricepal/, api/v1/database/migrations/versions/p01c943fa20ab_pricepal_decisions.py, docs/pricepal/decision-engine-v0.1.0.md, api/v1/database/migrations/versions/p01f812bc901a_pricepal_context_indexes.py, docs/pricepal/p-01-acceptance.md, api/modules/pricepal/ledger_purchases.py, verification/test_local_purchase_history.py, docs/pricepal/local-purchase-history.md
Evidence: E-P-01-001, E-P-01-002, E-P-01-003, E-P-01-004, E-P-01-005, E-P-01-006, E-P-01-007

### P-03

**Versioned offers, summary acceptance and conversation cards**

Repositories: backend, frontend. Requirements: NEG-*, ORD-02, ORD-03, ORD-04, ORD-05.

Scenarios: PP-15, PP-16, PP-17, PP-18, PP-19, PP-20, PP-21, PP-22, PP-32.

Next action: Local prerequisite verification restored after R01-F01 guest negotiation/claim repair and relevant backend/browser regressions. Retain existing module acceptance evidence. Track live providers, actual-model quality, manual accessibility/device and production operational acceptance separately under R-01.

Acceptance:

- [x] Persist immutable scoped offers with 24-hour validity and explicit summary acceptance. (passed)
- [x] Implement seller exception/approval and clear expiry/stale state in the UI. (passed)
- [x] Verify duplicate acceptance, takeover races and no agreement from ambiguous text. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/offers/, api/v1/database/migrations/versions/p03a710dc452b_versioned_offers.py, Frontend/components/conversations/offers.tsx, api/v1/database/migrations/versions/p03b821ed563c_direct_seller_offers.py, docs/pricepal/offers-v0.1.0.md
Evidence: E-P-03-001

### P-02

**Conversation model orchestration**

Repositories: backend, frontend. Requirements: NEG-*, BUY-04, SEC-*, OBS-*.

Scenarios: PP-03, PP-04, PP-08, PP-12, PP-13, PP-14, PP-27, PP-28, PP-29, PP-30, PP-31.

Next action: Owner EC2 logs confirm continued Gemini failures followed by Groq interpretation invalid_output on revised budgets and explanations. E-P02-009 verifies a typed wire-to-domain projection repair, explanation intent and safe output_issue diagnostics. Deploy and retest fresh buyer follow-ups; historic invalid-output subtype is unknown and live language acceptance remains open under R-01. C-02 stays paused.

Acceptance:

- [x] Add a selected model adapter with store-scoped context and structured interpretation. (passed)
- [x] Generate buyer-safe explanations only from authorized outputs; clarify uncertainty. (passed)
- [x] Test prompt injection, authority leakage, handoff races, timeout/cost bounds and fallback. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/dialogue, api/infrastructure/worker.py, api/modules/conversations/service.py, api/modules/conversations/http.py, api/modules/pricepal/service.py, api/v1/database/migrations/versions/p02d265cb907a_assistant_turns.py, verification/test_dialogue_runner.py, verification/test_dialogue_service.py, verification/test_dialogue_gemini.py, scripts/evaluate_dialogue.py, scripts/verify_dialogue_migration.py, scripts/browser_verification.py, ../Frontend/components/conversations/workspace.tsx, ../Frontend/components/conversations/offers.tsx, ../Frontend/e2e/identity.spec.ts, docs/pricepal/conversation-model-v0.1.0.md, api/modules/dialogue/usage.py, api/v1/database/migrations/versions/p02e376dca18b_usage_rate_snapshot.py, scripts/pricepal_usage.py, verification/test_dialogue_usage.py, ops/observability/dashboards/pricepal.json, docs/pricepal/model-operations.md, docs/implementation/evidence/p-02-completion.md, api/modules/dialogue/expression.py, verification/test_marts_expression.py, docs/pricepal/marts-natural-conversation.md, verification/test_dialogue_failures.py, api/modules/dialogue/groq.py, api/modules/dialogue/routing.py, api/v1/database/migrations/versions/p02f20261203_model_routes.py, verification/test_dialogue_groq.py, verification/test_dialogue_routing.py, docs/pricepal/provider-failover.md, verification/test_dialogue_continuity.py
Evidence: E-P02-001, E-P02-002, E-P02-003, E-P02-004, E-P02-005, E-P02-006, E-P02-007, E-P02-008, E-P02-009

### C-01

**Durable multi-store cart and single-store checkout**

Repositories: backend, frontend. Requirements: ORD-*, BUY-*, FUL-03.

Scenarios: MP-06, PP-19.

Next action: Local durable cart and one-store immutable order-construction scope is verified using retained passing C-01 evidence now that DEC-12 is resolved. No unchanged cart tests are repeated solely for this status. C-02 still owns actual paid multi-line/store-credit and revised provider integration; T-05 owns new refund policy execution/disclosures. This verification does not certify those separate paths.

Acceptance:

- [x] Group persistent cart items by store and preserve verified guest linking. (passed)
- [x] Create one-store checkout with immutable item/quantity/terms snapshots. (passed)
- [x] Validate server-side prices/identity/availability; leave other stores in the cart. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/commerce, api/infrastructure/identity/guests.py, api/v1/database/migrations/versions/c01a487edb29c_durable_market_cart.py, verification/test_marketplace_cart.py, scripts/verify_cart_migration.py, Frontend/components/commerce/cart.tsx, Frontend/app/cart/page.tsx, api/modules/commerce/checkout.py, api/v1/database/migrations/versions/c01b598fec30d_checkout_reviews.py, Frontend/components/commerce/checkout-review.tsx, scripts/verify_checkout_migration.py, api/infrastructure/identity/guest_browser.py, Frontend/lib/cart-session.ts, verification/test_guest_cart_http.py, api/modules/commerce/fulfilment.py, api/modules/commerce/fulfilment_http.py, api/modules/commerce/fulfilment_schemas.py, api/v1/database/migrations/versions/c01c609afe41e_fulfilment_settings.py, verification/test_fulfilment.py, Frontend/components/commerce/fulfilment-settings.tsx, Frontend/components/commerce/fulfilment-picker.tsx, Frontend/app/(seller)/fulfilment/page.tsx, docs/implementation/evidence/c-01-completion-boundaries.md, docs/implementation/evidence/review-ui-integration-2026-10-24.md, Frontend/docs/design/approved-ui.md, docs/implementation/evidence/review-ui-work-2026-10-24.md, Frontend/components/commerce/checkout-shell.tsx, Frontend/components/commerce/checkout.module.css, docs/implementation/evidence/c-01-approved-checkout-ui.md, api/modules/commerce/allocation.py, verification/test_commerce_allocation.py, docs/implementation/evidence/c-01-financial-calculation-foundation.md, docs/implementation/evidence/c-01-discount-refund-arithmetic.md, api/modules/commerce/benefits.py, api/modules/commerce/benefit_models.py, api/modules/commerce/benefits_http.py, api/v1/database/migrations/versions/c01d20261026d_launch_benefits.py, scripts/import_merchant_waitlist.py, scripts/verify_benefit_migration.py, verification/test_merchant_benefits.py, Frontend/components/seller/MerchantBenefits.tsx, docs/commerce/merchant-launch-benefits.md, docs/implementation/evidence/c-01-launch-benefits.md, api/modules/commerce/financials.py, api/modules/commerce/financial_models.py, api/v1/database/registry.py, api/v1/database/migrations/env.py, api/v1/database/migrations/versions/c01e20261026e_financial_review_terms.py, scripts/verify_financial_terms_migration.py, verification/test_checkout_financial_terms.py, docs/commerce/checkout-financial-reviews.md, docs/implementation/evidence/c-01-financial-review-terms.md, api/modules/commerce/promotion_models.py, api/modules/commerce/promotion_schemas.py, api/modules/commerce/promotions.py, api/modules/commerce/promotions_http.py, api/v1/database/migrations/versions/c01f20261026f_merchant_promotions.py, verification/test_merchant_promotions.py, scripts/verify_promotions_migration.py, Frontend/components/commerce/promotion-settings.tsx, Frontend/app/(seller)/promotions/page.tsx, docs/commerce/merchant-promotions.md, docs/implementation/evidence/c-01-merchant-promotions.md, api/modules/commerce/order_models.py, api/modules/commerce/orders.py, api/modules/commerce/orders_http.py, api/modules/commerce/retention.py, api/v1/database/migrations/versions/c01g20261026g_unpaid_checkout_orders.py, api/infrastructure/jobs/pump.py, api/infrastructure/settings.py, api/infrastructure/telemetry.py, verification/test_checkout_orders.py, scripts/cleanup_commerce.py, scripts/verify_checkout_order_migration.py, Frontend/components/commerce/orders.tsx, Frontend/components/commerce/orders.module.css, Frontend/app/orders/page.tsx, Frontend/app/orders/[orderId]/page.tsx, docs/commerce/unpaid-checkout-orders.md, docs/implementation/evidence/c-01-local-flow-completion.md, api/v1/database/migrations/versions/c01h20261026h_review_retention_index.py
Evidence: E-C01-001, E-C01-002, E-C01-003, E-C01-004, E-C01-005, E-C01-006, E-C01-007, E-C01-008, E-C01-009, E-C01-010, E-C01-011, E-C01-012, E-C01-013, E-C01-014, E-C01-015

### C-02

**Reservation and stock/payment race protocol**

Repositories: backend, frontend. Requirements: ORD-*, PAY-*, CAT-08.

Scenarios: PP-23, PP-24, PP-25, PP-26.

Next action: E-C02-045 implements immutable multi-item basket/child mapping, exact milestone transport and complete-held-set guards: 69 checks passed, one pre-existing browser opt-in case not run. No multi-item payment is enabled; existing STANDARD flow remains unchanged. Next: exact meeting-described split-payment protocol and selective-held refund/cash references, then durable versioned binding, capture/stock, child release, commission/delivery/refund and real UI/provider lifecycle wiring. Current public schema supports seller-paid milestone fees/delivery but generic dispute resolution closes all pending children; never use it for a subset or pre-release unrelated items. Preserve owner-verified normal sandbox purchase/payout, basic deployed refund/withdrawal and actual waitlist cash acceptance queue, and post-launch advanced-refund deferrals; do not invent seller-notified 24-hour API behavior.

Acceptance:

- [x] Implement merchant stock policy, reservation consumption/expiry and explicit payment uncertainty states. (passed)
- [ ] Apply the validated provider protocol without silently reserving under payment-secures-stock policy. (pending)
- [x] Demonstrate last-unit concurrency, retries, out-of-order confirmation and required refund/recovery path. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/commerce/reservation_models.py, api/modules/commerce/reservations.py, api/v1/database/migrations/versions/c02a20261026a_stock_reservations.py, api/infrastructure/jobs/pump.py, api/infrastructure/settings.py, api/infrastructure/telemetry.py, verification/test_stock_reservations.py, scripts/verify_stock_reservation_migration.py, docs/commerce/stock-reservation-foundation.md, docs/implementation/evidence/c-02-reservation-foundation.md, api/modules/commerce/payment_models.py, api/modules/commerce/payments.py, api/modules/commerce/orders.py, api/v1/database/migrations/versions/c02b20261026b_payment_stock_coordination.py, api/v1/database/migrations/versions/c02c20261026c_payment_reconciliation_indexes.py, verification/test_payment_stock_coordination.py, scripts/verify_payment_coordination_migration.py, docs/commerce/payment-stock-coordination.md, docs/implementation/evidence/c-02-local-completion.md, api/infrastructure/payluk.py, api/infrastructure/payluk_customers.py, api/infrastructure/payluk_webhooks.py, scripts/check_payluk_staging.py, scripts/verify_payluk_customers.py, verification/test_payluk_staging.py, verification/test_payluk_customers.py, verification/test_payluk_webhooks.py, verification/isolation.py, verification/test_isolation.py, docs/commerce/payluk-staging.md, api/infrastructure/payluk_crypto.py, api/infrastructure/payluk_models.py, api/infrastructure/payluk_persistence.py, api/infrastructure/payluk_http.py, api/v1/app/router/routers.py, api/v1/database/registry.py, api/v1/database/migrations/env.py, api/v1/database/migrations/versions/c02d20261113a_payluk_staging_intake.py, scripts/verify_payluk_migration.py, verification/test_payluk_persistence.py, verification/test_settings.py, compose.dev.yaml, .env.compose.example, docs/commerce/payluk-owner-briefing.md, docs/configuration/reference.md, api/infrastructure/payluk_api.py, api/infrastructure/payluk_checkout.py, api/infrastructure/payluk_execution_models.py, api/infrastructure/payluk_json.py, api/infrastructure/payluk_monitoring.py, api/infrastructure/payluk_reconciliation.py, api/v1/database/migrations/versions/c02e20261113b_payluk_reconciliation.py, docs/commerce/payluk-checkout-activation-blocker.md, docs/implementation/evidence/payluk-test-collection-2026-11-14.json, scripts/report_payluk_webhook_discovery.py, docs/commerce/payluk-webhook-discovery.md, api/infrastructure/payluk_capture.py, verification/test_payluk_capture.py, docs/commerce/payluk-capture-binding.md, api/infrastructure/payluk_order_models.py, api/infrastructure/payluk_order_bindings.py, api/v1/database/migrations/versions/c02f20261114a_payluk_order_bindings.py, verification/test_payluk_order_bindings.py, docs/commerce/payluk-order-binding.md, api/infrastructure/payluk_sessions.py, api/infrastructure/payluk_session_models.py, api/v1/database/migrations/versions/c02g20261114b_payluk_session_dispatch.py, verification/test_payluk_sessions.py, docs/commerce/payluk-session-dispatch.md, api/infrastructure/payluk_budget.py, api/infrastructure/payluk_escrows.py, api/infrastructure/payluk_escrow_models.py, api/v1/database/migrations/versions/c02h20261114c_payluk_escrow_dispatch.py, verification/test_payluk_escrows.py, docs/commerce/payluk-escrow-dispatch.md, api/infrastructure/payluk_capture_workflow.py, api/infrastructure/payluk_capture_models.py, api/v1/database/migrations/versions/c02i20261114d_payluk_capture_checkpoints.py, verification/test_payluk_capture_workflow.py, docs/commerce/payluk-capture-checkpoints.md, api/infrastructure/payluk_application.py, verification/test_payluk_application.py, docs/commerce/payluk-capture-application.md, api/v1/database/migrations/versions/c02j20261114e_payluk_application.py, verification/test_payluk_payment_races.py, verification/test_payluk_account_recovery.py, api/infrastructure/payluk_review.py, api/infrastructure/payluk_review_models.py, api/v1/database/migrations/versions/c03d20261117d_payluk_reverification.py, scripts/reverify_payluk_capture.py, verification/test_payluk_review.py, docs/commerce/payluk-reverification.md, api/infrastructure/payluk_settlement_guard.py, verification/test_payluk_settlement_guard.py, docs/commerce/payluk-settlement-safety.md, api/v1/database/migrations/versions/c03e20261117e_payluk_settlement_projection.py, scripts/backfill_payluk_settlements.py, api/infrastructure/payluk_settlement_cases.py, api/v1/database/migrations/versions/c03f20261117f_payluk_settlement_cases.py, verification/test_payluk_settlement_cases.py, docs/commerce/payluk-settlement-review.md, verification/test_payluk_capture_discovery.py, docs/commerce/payluk-funding-discovery.md, docs/commerce/payluk-completion-checklist.md, api/infrastructure/payluk_settlement_poll.py, api/infrastructure/payluk_settlement_poll_models.py, api/v1/database/migrations/versions/c03g20261117g_payluk_settlement_poll.py, verification/test_payluk_settlement_poll.py, docs/commerce/payluk-settlement-polling.md, api/v1/database/migrations/versions/c03h20261117h_payluk_payment_poll.py, docs/commerce/payluk-bank-refund-contract.md, docs/commerce/payluk-bank-refund-provider-questions.md, docs/implementation/evidence/payluk-bank-refund-blocker-2026-11-17.json, verification/test_refund_buyer_fee.py, api/modules/buyer_wallet/models.py, api/modules/buyer_wallet/contracts.py, api/modules/buyer_wallet/provider.py, api/modules/buyer_wallet/service.py, api/modules/buyer_wallet/accounting.py, api/modules/buyer_wallet/refunds.py, api/modules/buyer_wallet/runner.py, api/modules/buyer_wallet/http.py, api/v1/database/migrations/versions/c03i20261117i_refund_fee_consent.py, api/v1/database/migrations/versions/c03j20261118j_buyer_wallet.py, verification/test_buyer_wallet_contracts.py, verification/test_buyer_wallet_workflow.py, docs/commerce/payluk-buyer-wallet.md, docs/commerce/payluk-seller-settlement-plan.md, frontend:components/commerce/buyer-wallet.tsx, frontend:app/account/wallet/page.tsx, api/infrastructure/payluk_seller_settlement.py, scripts/report_payluk_seller_settlement.py, verification/test_payluk_seller_settlement.py, verification/test_payluk_seller_preflight.py, docs/commerce/payluk-seller-settlement-contract.md, docs/implementation/evidence/c-02-seller-preflight-2026-11-18.md, docs/implementation/evidence/payluk-seller-contract-2026-11-18.json, api/infrastructure/payluk_seller_bank.py, api/infrastructure/payluk_seller_bank_http.py, verification/test_payluk_seller_bank.py, docs/commerce/payluk-seller-bank-setup.md, api/modules/commerce/refund_fees.py, api/modules/commerce/refund_fee_models.py, verification/test_refund_fee_policy.py, docs/commerce/refund-fee-policy.md, docs/commerce/refund-store-credit.md, api/modules/commerce/store_credit.py, api/modules/commerce/store_credit_models.py, api/modules/commerce/store_credit_http.py, api/v1/database/migrations/versions/c03m20261118m_store_credit.py, verification/test_store_credit.py, api/modules/commerce/seller_obligations.py, api/v1/database/migrations/versions/c03n20261118n_credit_obligation_index.py, docs/commerce/seller-refund-obligations.md, frontend:components/commerce/merchant-proceeds.tsx, api/infrastructure/payluk_commissions.py, api/infrastructure/payluk_commission_models.py, api/v1/database/migrations/versions/c03o20261118o_commission_observations.py, scripts/reconcile_payluk_commission.py, verification/test_payluk_commissions.py, docs/commerce/payluk-commission-reconciliation.md, api/infrastructure/payluk_commission_updates.py, api/modules/commerce/commission_safety.py, api/v1/database/migrations/versions/c03p20261118p_commission_resources.py, verification/test_payluk_commission_updates.py, docs/commerce/payluk-commission-updates.md, api/infrastructure/payluk_commission_poll.py, api/v1/database/migrations/versions/c03q20261118q_commission_poll.py, verification/test_payluk_commission_poll.py, docs/commerce/payluk-commission-polling.md, docs/commerce/payluk-item-3-closeout.md, docs/commerce/payluk-provider-acceptance-matrix.md, docs/commerce/payluk-provider-response-template.md, docs/commerce/payluk-lifecycle-acceptance.md, docs/implementation/evidence/c-02-lifecycle-baseline-2026-11-18.md, api/infrastructure/payluk_sandbox.py, api/infrastructure/payluk_sandbox_http.py, api/infrastructure/payluk_sandbox_models.py, api/v1/database/migrations/versions/c03r20261118r_sandbox_checkout.py, verification/test_payluk_sandbox.py, frontend:components/commerce/payluk-test-checkout.tsx, frontend:app/payments/test/page.tsx, docs/commerce/payluk-manual-testing.md, docs/implementation/provider-integration-standard.md, docs/commerce/local-provider-migrations.md, verification/test_payluk_runtime_config.py, api/v1/database/migrations/versions/c03s20261119c_payluk_environment_scope.py, verification/test_payluk_environment_migration.py, docs/commerce/payluk-runtime-configuration.md, docs/commerce/payluk-meeting-confirmations-2026-11-26.md, api/infrastructure/payluk_payout.py, api/v1/database/migrations/versions/c02a20261126a_wallet_reversals.py, verification/test_payluk_payout_quotes.py, docs/implementation/evidence/payluk-withdrawal-returns-2026-11-26.md, api/modules/buyer_wallet/funding.py, api/modules/buyer_wallet/funding_models.py, api/modules/buyer_wallet/funding_runner.py, api/modules/buyer_wallet/funding_http.py, api/modules/buyer_wallet/transfers.py, api/v1/database/migrations/versions/c02b20261126b_refund_funding.py, verification/test_refund_funding.py, verification/test_refund_funding_contracts.py, docs/commerce/payluk-refund-funding.md, docs/implementation/evidence/payluk-refund-funding-2026-11-26.md, frontend:components/commerce/refund-funding.tsx, frontend:e2e/refund-funding.spec.ts, api/modules/buyer_wallet/released.py, api/v1/database/migrations/versions/c02c20261126c_released_refunds.py, verification/test_released_wallet_refunds.py, verification/test_durable_payout_dispatch.py, docs/implementation/evidence/payluk-released-refunds-2026-11-27.md, api/modules/commerce/refund_financing.py, docs/implementation/evidence/payluk-withdrawn-proceeds-financing-2026-11-28.md, docs/commerce/payluk-launch-closeout.md, docs/implementation/evidence/payluk-launch-closeout-2026-11-28.md, api/infrastructure/payluk_release.py, api/modules/commerce/item_release.py, api/modules/commerce/receipts.py, api/modules/commerce/shipment_lifecycle.py, verification/test_payluk_release.py, verification/test_guarded_item_release.py, docs/commerce/payluk-seller-claim-contract.md, docs/implementation/evidence/payluk-receipt-release-safety-2026-12-02.md, api/infrastructure/payluk_basket_plan.py, verification/test_payluk_basket_plan.py, docs/commerce/payluk-multi-item-checkout.md, api/infrastructure/payluk_milestone_contract.py, verification/test_payluk_milestone_contract.py, verification/test_payluk_basket_order.py, docs/implementation/evidence/payluk-multi-item-contracts-2026-12-02.md
Evidence: E-C02-001, E-C02-002, E-C02-003, E-C02-004, E-C02-005, E-C02-006, E-C02-007, E-C02-008, E-C02-009, E-C02-010, E-C02-011, E-C02-012, E-C02-013, E-C02-014, E-C02-015, E-C02-016, E-C02-017, E-C02-018, E-C02-019, E-C02-020, E-C02-021, E-C02-022, E-C02-023, E-C02-024, E-C02-025, E-C02-026, E-C02-027, E-C02-028, E-C02-029, E-C02-030, E-C02-031, E-C02-032, E-C02-033, E-C02-034, E-C02-035, E-C02-036, E-C02-037, E-C02-038, E-C02-039, E-C02-040, E-C02-041, E-C02-042, E-C02-043, E-C02-044, E-C02-045

### T-01

**Item allocations, immutable ledger and reconciliation**

Repositories: backend. Requirements: PAY-*, DSP-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Preserve existing item allocation and balanced ledger evidence. Implement/verify changed retained-commission seller-funding and actual waiver/cash-supplement legs with T-03/T-05; provider custody/capability answers are recorded. Reconcile actual scoped transactions and preserve old paid terms before release acceptance.

Acceptance:

- [x] Implement exact item/quantity allocations, balanced journals and deterministic charges/fee distribution. (passed)
- [ ] Separate held/disputed/available/processing amounts and reconcile provider operations. (pending)
- [x] Verify conservation, partial quantities, rollback and duplicate event processing. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/commerce/ledger_models.py, api/modules/commerce/ledger.py, api/modules/commerce/ledger_http.py, api/modules/commerce/payments.py, api/modules/pricepal/ledger_purchases.py, api/v1/database/migrations/versions/t01a20261026a_immutable_ledger.py, verification/test_commerce_ledger.py, scripts/verify_ledger_migration.py, docs/commerce/ledger-and-reconciliation.md, docs/implementation/evidence/t-01-local-ledger.md
Evidence: E-T01-001

### T-02

**Delivery, pickup and verified handover**

Repositories: backend, frontend. Requirements: FUL-*, PAY-02, PAY-04.

Scenarios: MP-07, MP-08, MP-10.

Next action: Packing accuracy/default selection fixed and locally verified: 67 backend and 6 desktop/mobile checks (E-T02-020). Deploy backend/frontend together, then merchants must confirm actual packing/defaults for new delivery. Provider-origin signed sandbox intake now passed with EC2 logs/report (E-T02-021); current Test URL saved, two earlier matched intakes and no overdue reads observed. Next correlate a deployed known-order callback to canonical refresh and buyer receipt/notification; perform physical/live pickup, waybill and delivery acceptance, plus unresolved carrier return/cancellation cost checks.

Acceptance:

- [ ] Implement MartsPlaza provider delivery and eligible physical-store pickup with confirmed packing and verified quotes/serviceability; merchant-managed delivery is deferred. (pending)
- [ ] Enforce dispatch/ready/pickup deadlines, explicit extensions and secure buyer-held handover proofs. (pending)
- [x] Deliver truthful tracking and verified item/shipment linkage. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/commerce/shipment_models.py, api/modules/commerce/shipments.py, api/modules/commerce/payments.py, api/modules/commerce/orders.py, api/v1/database/migrations/versions/t02a20261026a_fulfilment_scope.py, verification/test_order_fulfilment.py, scripts/verify_fulfilment_migration.py, scripts/browser_verification.py, docs/commerce/fulfilment-foundation.md, docs/implementation/evidence/t-02-fulfilment-foundation.md, api/modules/commerce/shipment_http.py, api/modules/commerce/shipment_lifecycle.py, api/v1/database/migrations/versions/t02b20261027b_fulfilment_lifecycle.py, verification/test_fulfilment_lifecycle.py, verification/test_fulfilment_lifecycle_http.py, scripts/migrate_fulfilment_verification.py, api/infrastructure/shipbubble.py, scripts/check_shipbubble_sandbox.py, verification/test_shipbubble_sandbox.py, docs/commerce/shipbubble-sandbox.md, api/modules/shipping/service.py, api/modules/shipping/schemas.py, api/modules/shipping/models.py, api/modules/shipping/crypto.py, api/modules/shipping/provider.py, api/infrastructure/shipbubble_adapter.py, api/infrastructure/shipping_provider.py, api/modules/shipping/http.py, api/v1/database/migrations/versions/t02c20261119a_shipping_preparation.py, verification/test_shipping_preparation.py, frontend:components/commerce/shipping-test.tsx, frontend:app/(seller)/fulfilment/shipping-test/page.tsx, docs/commerce/shipbubble-preparation.md, docs/implementation/provider-integration-standard.md, api/modules/shipping/booking.py, verification/test_shipping_booking.py, docs/commerce/shipbubble-booking.md, api/modules/shipping/tracking.py, api/modules/shipping/webhook.py, api/modules/shipping/report.py, api/v1/database/migrations/versions/t02e20261119d_shipping_tracking.py, verification/test_shipping_tracking.py, docs/commerce/shipbubble-tracking.md, docs/implementation/evidence/shipping-category-upstream-review-2026-11-24.md, docs/implementation/evidence/shipping-tracking-reference-review.md, api/modules/shipping/packing.py, api/modules/shipping/checkout_quotes.py, api/modules/shipping/paid_parcels.py, api/v1/database/migrations/versions/t02e20261125a_shipping_profiles.py, verification/test_shipping_packing.py, verification/shipping_quote_fixture.py, frontend:components/commerce/shipping-settings.tsx, frontend:components/commerce/fulfilment-picker.tsx, docs/commerce/shipbubble-packing-and-checkout.md, docs/implementation/evidence/shipping-packing-checkout-review.md, api/modules/shipping/paid_scope.py, api/infrastructure/telemetry.py, verification/shipbubble_acceptance.py, docs/implementation/evidence/shipping-issue-6-completion.md, docs/implementation/evidence/shipbubble-resume-2026-12-02.md, docs/commerce/shipbubble-webhook-acceptance.md, docs/implementation/evidence/shipbubble-webhook-diagnostics-2026-12-02.md, docs/implementation/evidence/shipbubble-unsigned-callbacks-2026-12-02.md, api/modules/shipping/collection.py, verification/test_courier_collection.py, docs/commerce/courier-handover-flow.md, docs/implementation/evidence/courier-collection-boundary-2026-12-02.md, frontend:components/commerce/merchant-orders.tsx, frontend:components/commerce/fulfilment-lifecycle.tsx, frontend:e2e/courier-collection.spec.ts, api/modules/shipping/pickup.py, api/modules/shipping/documents.py, api/modules/notifications/order_updates.py, verification/test_courier_pickup.py, docs/commerce/shipbubble-delivery-operations-questions.md, docs/implementation/evidence/courier-pickup-waybill-2026-12-02.md, api/modules/shipping/cancellation.py, api/v1/database/migrations/versions/t02k20261202_courier_cancellations.py, verification/test_courier_cancellation.py, docs/implementation/evidence/courier-scheduled-cancellation-2026-12-02.md, docs/implementation/evidence/shipbubble-sandbox-cancellation-2026-12-02.md, docs/implementation/evidence/carrier-delivery-receipt-2026-12-06.md, docs/commerce/carrier-delivery-receipt-policy.md, verification/test_carrier_delivery_receipt.py, api/v1/database/migrations/versions/t02g20261206_carrier_delivery_review.py, docs/implementation/evidence/shipping-tracking-merge-2026-12-06.md, api/modules/shipping/contacts.py, verification/test_shipping_contacts.py, frontend:e2e/review-fixes.spec.ts, docs/implementation/evidence/packing-defaults-2026-12-06.md, docs/implementation/evidence/shipbubble-signed-intake-2026-12-06.md, frontend:e2e/shipping-packing.spec.ts
Evidence: E-T02-001, E-T02-002, E-T02-003, E-T02-004, E-T02-005, E-T02-006, E-T02-007, E-T02-008, E-T02-009, E-T02-010, E-T02-011, E-T02-012, E-T02-013, E-T02-014, E-T02-015, E-T02-016, E-T02-017, E-T02-018, E-T02-019, E-T02-020, E-T02-021

### T-03

**Item proceeds release and seller payouts**

Repositories: backend, frontend. Requirements: PAY-*, MER-03.

Scenarios: MP-10, MP-11, MP-15.

Next action: Buyer notification for verified OPENED/CLAIMED Payluk callbacks is implemented locally. Verify one notice on a bound order in the deployed sandbox, then exercise a separate claim that is disputed during the response window. Exact deadline and seller-request activation remain gated. 14 December read-only follow-up verified automatic Payluk sandbox closure and exactly one matching ₦980 seller-wallet credit. Completion was 12 December at 14:00 WAT, about 24h 17m after claim acceptance (E-T03-CLAIM-20261214). Do not repeat the claim. Correlate authenticated deployed callbacks and buyer notification timing, then verify a dispute during a separate pending claim window. The MartsPlaza seller-request release flow remains gated. Owner confirms both deployed release recoveries: Shea & Bloom resolved/booked; Kainos resolved/already_booked with legacy_operation_linked=true (E-T03-014). Refresh merchant payout status, then verify a post-recovery payout request and bank receipt; no additional bank/KYC step is indicated. Release-review recovery has local regression and owner-reported deployed-account evidence (E-T03-013/014); post-recovery payout acceptance remains pending. Waitlist snapshot adapter, dry-run/apply, original activation reconciliation and pending rebate liabilities implemented and locally verified (E-T03-012); both 29-entry roles are owner-approved eligible candidates. Deploy c01w20261207 and three repo updates, preview/import the private EC2 snapshot, and review unknown historical activation separately. Automatic cash rebate requires Payluk company-wallet-to-customer funding contract plus verified debit/credit and composite release reconciliation. Do not mark pending rebates paid or add them to available proceeds. Payluk notification-first seller-request contract and live bank/financial acceptance remain open.

Acceptance:

- [ ] Implement buyer receipt release and the owner-approved seller-requested Payluk notification/24-hour undisputed release process. (pending)
- [x] Enforce approved provider-specific payout eligibility (bank-only for launch Payluk) and atomic earmarking of requested available payout amounts. (passed)
- [ ] Demonstrate provider timeout lookup, idempotency, reversal/failure and reconciliation. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/commerce/receipt_models.py, api/modules/commerce/receipts.py, api/modules/commerce/orders_http.py, api/v1/database/migrations/versions/t03a20261027a_receipt_reviews.py, api/infrastructure/worker.py, verification/test_receipt_confirmation.py, docs/commerce/receipt-confirmation.md, docs/implementation/evidence/t-03-receipt-foundation.md, ../Frontend/components/commerce/receipt-confirmation.tsx, api/modules/commerce/payout_models.py, api/modules/commerce/payouts.py, api/modules/commerce/payout_adapters.py, api/modules/commerce/ledger_http.py, api/v1/database/migrations/versions/t03b20261027b_payout_reservations.py, api/v1/database/migrations/versions/t03c20261027c_payout_returns.py, verification/test_payouts.py, verification/test_payout_execution.py, docs/commerce/payout-orchestration.md, api/modules/commerce/execution_models.py, api/modules/commerce/payout_dispatch.py, api/modules/commerce/item_release.py, api/v1/database/migrations/versions/t03d20261027d_dispatch_item_release.py, verification/test_durable_payout_dispatch.py, verification/test_guarded_item_release.py, docs/commerce/dispatch-and-item-release.md, api/modules/commerce/release_orchestration.py, api/modules/commerce/finance_cases.py, api/modules/commerce/payout_statement.py, verification/test_finance_reconciliation.py, verification/test_release_orchestration.py, docs/commerce/release-orchestration-and-reconciliation.md, api/modules/commerce/orchestration_models.py, api/v1/database/migrations/versions/t03e20261027e_release_work_and_cases.py, api/v1/database/migrations/versions/t03f20261027f_payout_counter_evidence.py, docs/implementation/evidence/t-03-release-orchestration.md, api/modules/commerce/receipt_reminders.py, api/infrastructure/finance_monitoring.py, api/v1/database/migrations/versions/t03g20261028g_receipt_reminders.py, verification/test_receipt_reminders.py, verification/test_finance_monitoring.py, verification/test_finance_telemetry.py, ../Frontend/components/commerce/merchant-proceeds.tsx, ../Frontend/components/commerce/merchant-proceeds.module.css, ../Frontend/app/(seller)/seller/proceeds/page.tsx, ../Frontend/components/seller/MerchantDashboard.tsx, ops/observability/dashboards/finance.json, docs/implementation/financial-observability.md, docs/commerce/t03-provider-independent-completion.md, docs/implementation/evidence/t-03-local-completion.md, api/infrastructure/payluk_payout.py, verification/test_payluk_payout.py, docs/implementation/evidence/payluk-payout-recovery-review-2026-11-24.md, api/infrastructure/payluk_financial_evidence.py, api/infrastructure/payluk_release.py, verification/test_payluk_release.py, verification/test_payluk_financial_reads.py, docs/implementation/evidence/payluk-financial-evidence-review-2026-11-24.md, api/infrastructure/payluk_payout_quote_models.py, api/infrastructure/payluk_payout_quotes.py, api/v1/database/migrations/versions/t03h20261124a_payout_fee_quotes.py, verification/test_payluk_payout_quotes.py, docs/commerce/payluk-seller-payout-fees.md, docs/implementation/evidence/payluk-payout-fees-review-2026-11-24.md, api/v1/database/migrations/versions/t03i20261124b_payluk_bank_policy.py, verification/test_payluk_bank_policy.py, docs/product/merchant-verification-launch-policy.md, docs/implementation/evidence/payluk-bank-policy-review-2026-11-24.md, api/infrastructure/payluk_seller_bank.py, ../Frontend/components/seller/MerchantVerification.tsx, ../Frontend/components/seller/MerchantBankSetup.tsx, docs/implementation/evidence/carrier-delivery-receipt-2026-12-06.md, docs/commerce/carrier-delivery-receipt-policy.md, verification/test_carrier_delivery_receipt.py, api/v1/database/migrations/versions/t02g20261206_carrier_delivery_review.py, docs/commerce/payluk-release-contract-follow-up-2026-12-06.md, docs/implementation/evidence/waitlist-waiver-foundation-2026-12-07.md, docs/commerce/waitlist-import-and-waiver.md, api/modules/commerce/waitlist_import.py, api/modules/commerce/rebate_models.py, api/modules/commerce/rebates.py, verification/test_waitlist_reconciliation.py, api/v1/database/migrations/versions/c01w20261207_waitlist_rebates.py, frontend:components/seller/MerchantBenefits.tsx, api/infrastructure/payluk_claim_probe.py, scripts/probe_payluk_claim.py, scripts/report_payluk_claim_webhooks.py, verification/test_payluk_claim_probe.py, docs/commerce/payluk-claim-experiment.md, api/modules/notifications/payluk_claims.py, verification/test_payluk_claim_notification.py
Evidence: E-T03-001, E-T03-002, E-T03-003, E-T03-004, E-T03-005, E-T03-006, E-T03-007, E-T03-008, E-T03-009, E-T03-010, E-T03-011, E-T03-012, E-T03-013, E-T03-014, E-T03-CLAIM-20261210, E-T03-CLAIM-20261211, E-T03-CLAIM-20261214

### T-04

**Cancellation, item disputes and human decisions**

Repositories: backend, frontend. Requirements: CAN-*, DSP-*.

Scenarios: MP-09, MP-11, MP-12, MP-13.

Next action: Retain implemented item-case, cancellation, revised-price and decision/coverage evidence. Verify actual staff authority/runbooks, partner holds/refund finality and external notifications through E-04/E-05 and R-01. T-05 local implementation already exists; it is not the next unstarted module.

Acceptance:

- [x] Implement cancel-now/wait paths and paused dispatch with explicit revised-deal acceptance. (passed)
- [ ] Hold disputed quantities, record human decisions and enforce escalation/review clocks. (pending)
- [x] Test release/cancel/dispatch races and new evidence before money moves. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/commerce/cancellations.py, api/modules/commerce/cancellation_models.py, api/modules/commerce/orders_http.py, api/modules/commerce/shipments.py, api/modules/commerce/item_release.py, api/v1/database/migrations/versions/t04a20261028a_item_cancellation.py, verification/test_paid_cancellations.py, docs/commerce/item-cancellation.md, ../Frontend/components/commerce/paid-cancellation.tsx, ../Frontend/components/commerce/orders.tsx, ../Frontend/components/commerce/merchant-orders.tsx, api/modules/commerce/revised_deals.py, api/modules/commerce/retention_models.py, api/modules/commerce/disputes.py, api/modules/commerce/dispute_models.py, api/v1/database/migrations/versions/t04b20261028b_item_disputes.py, api/v1/database/migrations/versions/t04c20261028c_revised_deals.py, verification/test_retention_deals.py, verification/test_item_disputes.py, docs/commerce/revised-deals.md, docs/commerce/item-disputes.md, ../Frontend/components/commerce/retention-deal.tsx, ../Frontend/components/commerce/item-disputes.tsx, ../Frontend/components/commerce/dispute-links.tsx, api/modules/commerce/evidence.py, api/modules/commerce/evidence_models.py, api/v1/database/migrations/versions/t04d20261029d_private_evidence.py, verification/test_dispute_evidence.py, scripts/verify_dispute_evidence_migration.py, ../Frontend/components/commerce/dispute-evidence.tsx, api/modules/commerce/resolutions.py, api/modules/commerce/resolution_models.py, api/v1/database/migrations/versions/t04e20261029e_mutual_resolutions.py, verification/test_mutual_resolutions.py, scripts/verify_mutual_resolution_migration.py, ../Frontend/components/commerce/dispute-resolution.tsx, api/modules/commerce/human_decisions.py, api/modules/commerce/human_models.py, api/modules/commerce/coverage.py, api/modules/commerce/fulfilment_scope.py, api/modules/commerce/packing_models.py, api/v1/database/migrations/versions/t04f20261029f_human_reviews.py, api/v1/database/migrations/versions/t04g20261029g_packing_scopes.py, verification/test_human_dispute_reviews.py, verification/test_local_coverage_scope.py, verification/test_eligible_proceeds_rounding.py, scripts/verify_t04_completion_migrations.py, ../Frontend/components/commerce/decision-review.tsx, docs/commerce/t04-provider-independent-completion.md
Evidence: E-T04-001, E-T04-002, E-T04-003, E-T04-004, E-T04-005, E-T04-006

### T-05

**Returns, buyer-wallet refunds and withdrawals**

Repositories: backend, frontend. Requirements: DSP-*, PAY-*.

Scenarios: MP-14.

Next action: Implement seller-funded retained collected commission on protected refunds without buyer deductions, any-amount wallet cash supplements and post-release funding/recovery. Payluk capability is confirmed; current transfer minimum/adapter and credit conservation need alignment. Preserve original paid terms/accepted credit and valid unchanged return/withdrawal evidence; verify only changed funding/fee paths before current acceptance.

Acceptance:

- [x] Implement return/waiver evidence, seller confirmation and three-day return deadline. (passed)
- [ ] Verify approved refund credits to the provider-held buyer wallet; collect confirmed bank details and explicit fee consent only for separately requested eligible withdrawals. (pending)
- [ ] Verify food policy, exact delivery/quantity allocation, retained collected commission with seller-funded seller-fault refunds, any-amount cash supplements and uncertain-operation recovery. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/commerce/return_readiness.py, api/modules/commerce/disputes.py, verification/test_return_readiness.py, ../Frontend/components/commerce/return-readiness.tsx, docs/commerce/return-refund-readiness.md, api/modules/commerce/return_models.py, api/modules/commerce/returns.py, api/v1/database/migrations/versions/t05a20261029a_return_arrangements.py, verification/test_returns.py, scripts/verify_return_migration.py, ../Frontend/components/commerce/return-workflow.tsx, docs/commerce/return-arrangements.md, api/modules/commerce/after_sales_http.py, api/modules/commerce/after_sales_models.py, api/modules/commerce/after_sales_settlement.py, api/modules/commerce/refund_bank.py, api/modules/commerce/refund_execution.py, api/modules/commerce/refund_plans.py, api/modules/commerce/refund_runner.py, api/modules/commerce/refund_supplements.py, api/modules/commerce/return_policy.py, verification/test_refund_contracts.py, ../Frontend/components/commerce/refund-center.tsx, ../Frontend/components/commerce/return-policy-settings.tsx, docs/commerce/refund-coordination.md, ../Frontend/components/commerce/return-policy-summary.tsx, api/v1/database/migrations/versions/t05b20261029b_refund_contracts.py, api/v1/database/migrations/versions/t05c20261029c_return_review_phases.py, api/modules/commerce/deadline_refunds.py, api/modules/commerce/order_completion.py, api/modules/commerce/refund_reconciliation.py, verification/browser_refunds.py, verification/test_deadline_refund_sources.py, verification/test_return_policy_purchase.py, docs/commerce/t05-provider-independent-completion.md, api/v1/database/migrations/versions/t05f20261029f_final_bank_evidence.py, api/v1/database/migrations/versions/t05d20261029d_refund_shipment_fences.py, api/v1/database/migrations/versions/t05e20261029e_refund_reconciliation.py, api/v1/database/migrations/versions/t05g20261029g_deadline_refund_sources.py, docs/commerce/payluk-buyer-wallet.md, docs/implementation/evidence/c-02-buyer-wallet-2026-11-18.md
Evidence: E-T05-001, E-T05-002, E-T05-003, E-T05-004

### E-01

**Marketplace feed and exclusive storefront experience**

Repositories: backend, frontend. Requirements: STO-*, DIS-*, WEB-*.

Scenarios: MP-02, MP-03, MP-17, MP-18.

Next action: Local prerequisite verification restored after R01-F01 guest negotiation/claim repair and relevant backend/browser regressions. Retain existing module acceptance evidence. Track live providers, actual-model quality, manual accessibility/device and production operational acceptance separately under R-01.

Acceptance:

- [x] Implement product feed, explicit store/marketplace navigation and scoped search/filters. (passed)
- [x] Support optional interests/location and personalized projections using allowed signals. (passed)
- [x] Verify no silent scope widening and no cross-store private history in ranking. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/catalog/service.py, verification/test_catalog.py, Frontend/app/product/[productId]/page.tsx, Frontend/components/products/ProductDetail.tsx, Frontend/components/products/ProductDetail.module.css, Frontend/components/feed/LiveFeedPost.tsx, Frontend/e2e/identity.spec.ts, docs/implementation/evidence/e-01-product-detail.md, Frontend/components/navigation/PlatformHeader.tsx, Frontend/components/store/Storefront.tsx, Frontend/app/store/[storeId]/page.tsx, api/modules/discovery/service.py, api/modules/discovery/http.py, api/modules/pricepal/catalog_comparisons.py, api/modules/media/service.py, verification/test_discovery.py, verification/test_product_gallery.py, verification/test_catalog_comparison_source.py, scripts/verify_discovery_migration.py, Frontend/lib/discovery-preferences.ts, Frontend/components/feed/DiscoveryPreferencesForm.tsx, Frontend/components/store/MerchantDiscoveryLocation.tsx, docs/implementation/evidence/e-01-completion.md
Evidence: E-E01-001, E-E01-002, E-E01-003

### E-02

**Likes, private saves and verified review threads**

Repositories: backend, frontend. Requirements: DIS-04, REV-*.

Scenarios: MP-16.

Next action: Retain implemented review/thread/photo/moderation evidence. E-04 staff/MFA/assignment controls exist; accept actual staff roles/runbooks, private review-bucket policy and external report delivery before verified launch status.

Acceptance:

- [x] Implement counted likes, private saves and verified product/store reviews. (passed)
- [x] Preserve original reviews with merchant replies and buyer follow-ups. (passed)
- [ ] Add resolution-first prompts, moderation and abuse checks without blocking honest feedback. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/engagement/models.py, api/modules/engagement/http.py, api/v1/database/migrations/versions/e02a20261030a_product_engagement.py, verification/test_engagement.py, ../Frontend/hooks/useProductEngagement.ts, ../Frontend/components/feed/LiveFeedPost.tsx, docs/implementation/evidence/e-02-engagement-progress.md, api/modules/engagement/reviews.py, api/modules/engagement/reviews_http.py, api/modules/engagement/review_models.py, api/modules/engagement/moderation.py, verification/test_purchase_reviews.py, api/v1/database/migrations/versions/e02b20261030b_purchase_reviews.py, api/v1/database/migrations/versions/e02c20261030c_review_moderation.py, ../Frontend/components/reviews/reviews.tsx, ../Frontend/app/orders/[orderId]/review/page.tsx, api/modules/engagement/photos.py, api/v1/database/migrations/versions/e02d20261030d_review_photos.py, api/modules/media/service.py, api/infrastructure/identity/boundary.py, api/infrastructure/settings.py, docs/engagement/reviews.md, docs/implementation/evidence/e-02-completion.md
Evidence: E-E02-001, E-E02-002

### E-03

**Merchant operational workspace**

Repositories: backend, frontend. Requirements: MER-*, PAY-*, FUL-*, OBS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Retain the implemented merchant workspace and current API/approved UI integration. Resolve T-03/T-05 provider limits and accept actual staff/notification operation; E-04/E-05 code already exists and is not a new module to start.

Acceptance:

- [x] Integrate decisions needed, fulfilment, Marts activity, stock, proceeds and payouts. (passed)
- [x] Show presence, deadlines and held/available/processing amounts accurately. (passed)
- [x] Verify owner-only access and trusted read-model financial totals. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/merchant_workspace/catalog.py, api/modules/merchant_workspace/operations.py, api/modules/merchant_workspace/attention.py, api/modules/merchant_workspace/http.py, api/infrastructure/telemetry.py, verification/test_merchant_workspace.py, verification/test_telemetry.py, ../Frontend/components/seller/MerchantDashboard.tsx, ../Frontend/e2e/identity.spec.ts, docs/merchant/workspace.md
Evidence: E-E03-001

### E-04

**Human support workspace**

Repositories: backend, frontend. Requirements: DSP-*, SEC-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Dedicated AdminUser/AdminSession authentication, preserved staff audit actors, MFA/permissions/assignment boundaries and coordinated admin + Frontend staff sign-in are locally repaired and verified under E-R03-023 (89 distinct backend checks; 12 admin and 16 Frontend browser checks). Deploy Backend migrations through a01r20261207 plus both interfaces together and verify hosted staff onboarding/assigned case work. DEC-07 named operators, training/runbook/SLO/recovery and independent-security signoff, plus actual provider/notification acceptance remain open; staff decisions never themselves move money. Prototype-only functions remain planned with no fake operating controls.

Acceptance:

- [x] Implement scoped case/evidence access and accountable support resolution/review controls. (passed)
- [x] Apply strong privileged authentication and required audit separation. (passed)
- [x] Exercise real support runbooks with synthetic cases. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/support/access.py, api/modules/support/cases.py, api/modules/support/http.py, api/modules/support/models.py, api/v1/database/migrations/versions/e04a20261104a_support_access.py, scripts/support_staff.py, verification/test_support_access.py, ../Frontend/app/support/page.tsx, ../Frontend/components/support/SupportWorkspace.tsx, docs/support/staff-access.md, ../Frontend/components/support/CaseActions.tsx, ../Frontend/components/support/CaseActions.module.css, api/modules/support/work.py, api/v1/database/migrations/versions/e04b20261105b_support_work.py, api/v1/database/migrations/versions/e04c20261105c_support_audit_indexes.py, api/v1/database/migrations/versions/e04d20261105d_staff_command_scope.py, verification/test_support_work.py, docs/support/runbooks.md, ../Frontend/components/support/WorkPanel.tsx
Evidence: E-E04-001, E-E04-002, E-E04-003

### E-05

**In-app, push and email notification foundation**

Repositories: backend, frontend. Requirements: NTF-*, OBS-*, CFG-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Complete actual SMTP sender/domain and real-device Web Push acceptance under DEC-10. Local consent, private inbox, encrypted subscriptions, durable delivery/recovery and workflow integrations already exist; E-07 is implemented. Provider acknowledgement alone does not prove device display.

Acceptance:

- [ ] Implement channel adapters, preferences, consent/subscriptions and recipient-safe events. (pending)
- [x] Verify retry/deduplication, deep links and truthful channel outcomes. (passed)
- [x] Provide reusable deadline/reminder notification contracts for domain integrations. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/v1/app/notifications/notification_manager.py, api/v1/app/notifications/notification_resource.py, frontend:components/notifications/NotificationsView.tsx, docs/implementation/notifications.md, api/v1/app/notifications/preferences.py, api/v1/database/migrations/versions/e05a20261106a_notification_preferences.py, frontend:components/notifications/NotificationPreferences.tsx, api/v1/app/notifications/push.py, api/v1/database/migrations/versions/e05b20261106b_push_subscriptions.py, frontend:components/notifications/BrowserPushPreferences.tsx, frontend:public/notification-sw.js, api/modules/notifications/events.py, api/modules/notifications/models.py, api/modules/notifications/runner.py, api/modules/notifications/smtp.py, api/infrastructure/worker.py, api/v1/database/migrations/versions/e05c20261106c_notification_delivery.py, api/modules/notifications/web_push.py, api/v1/database/migrations/versions/e05d20261106d_push_delivery.py, scripts/generate_web_push_config.py, api/modules/notifications/reminders.py, api/modules/commerce/receipt_reminders.py, api/modules/notifications/operations.py, api/v1/database/migrations/versions/e05e20261107e_notification_recovery.py, docs/implementation/notification-operations.md, frontend:e2e/notifications.spec.ts
Evidence: E-E05-001, E-E05-002, E-E05-003

### E-06

**Frontend performance, media caching and SEO acceptance**

Repositories: backend, frontend. Requirements: WEB-*, STO-*, SEC-*, OBS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Development domains and scoped backend/Cloudflare deployments are available. Verify real CDN HIT/expiry/purge and urgent takedown, deployed performance/SEO/privacy budgets, actual device/accessibility and real-user metrics under DEC-11/R-01/R-02. E-07 implementation already exists; scoped smoke checks do not certify the full CDN/product acceptance.

Acceptance:

- [x] Verify optimized media, public rendering/metadata/sitemaps and bounded feed loading. (passed)
- [ ] Enforce private/personalized cache boundaries and timely public invalidation. (pending)
- [x] Measure representative browser journeys and accessibility; do not imply full-journey speed from one page. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: frontend:lib/site-config.ts, frontend:lib/server/site.ts, frontend:lib/server/sitemap.ts, frontend:lib/store-seo.ts, frontend:app/robots.ts, frontend:app/sitemap.xml/route.ts, frontend:app/sitemaps/stores/[page]/route.ts, frontend:app/sitemaps/products/[page]/route.ts, frontend:app/store/[storeId]/page.tsx, frontend:app/product/[productId]/page.tsx, frontend:components/feed/SocialFeed.tsx, frontend:e2e/seo.spec.ts, frontend:e2e/web-quality.spec.ts, api/modules/catalog/http.py, docs/implementation/web-performance-seo.md, docs/implementation/evidence/e-06-web-quality-2026-11-07.md
Evidence: E-E06-001, E-E06-002, E-E06-003

### E-07

**Workflow notifications, observability and runbook integration**

Repositories: backend, frontend. Requirements: NTF-*, OBS-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Proceed in sequence to R-01 release-candidate browser/integration and invariant acceptance. Complete production paging/receiver ownership, SLO/security/recovery signoff and real sender/device/provider acceptance with the existing release gates; local completion evidence does not clear these gates.

Acceptance:

- [x] Complete all workflow event/trace/metric/audit and notification contracts. (passed)
- [ ] Verify deadline reminders, export outage, dashboards, actual alerts and owning runbooks. (pending)
- [x] Validate business privacy and event idempotency across full flows. (passed)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: api/modules/notifications/seller_reviews.py, api/modules/notifications/events.py, api/modules/conversations/service.py, api/infrastructure/worker.py, verification/test_seller_review_notifications.py, verification/test_notification_broker.py, docs/implementation/workflow-notifications.md, api/modules/notifications/order_updates.py, api/modules/commerce/shipments.py, api/modules/commerce/shipment_lifecycle.py, api/modules/commerce/receipts.py, verification/test_order_notifications.py, frontend:lib/notification-links.ts, frontend:components/notifications/NotificationsView.tsx, docs/implementation/evidence/e-07-order-updates-2026-11-07.md, api/modules/notifications/activity.py, api/infrastructure/notification_monitoring.py, api/v1/database/registry.py, api/infrastructure/jobs/pump.py, ops/observability/dashboards/notifications.json, ops/observability/rules.yaml, ops/observability/alert_capture.py, ops/observability/tempo.yaml, scripts/verify_notification_observability.py, verification/test_notification_activity.py, docs/implementation/notification-operations.md, docs/implementation/evidence/e-07-completion-2026-11-07.md, frontend:scripts/notification-links.test.mjs
Evidence: E-E07-001, E-E07-002, E-E07-003

### R-01

**Critical browser/integration and invariant acceptance**

Repositories: backend, frontend. Requirements: TST-*, AUTH-*, SEC-*, OPS-*.

Scenarios: MP-*, PP-*.

Next action: Eligible seller claim now measured as pending OPENED/CLAIMED with zero available cash, not immediate release (E-T03-CLAIM-20261211). Actual callback, buyer notice and next-day automatic release remain pending; retain the current journal and use read-only observations. Database activity optimization implemented locally: bounded per-lane/search/deadline idle backoff, sixty-second database aggregates, single-owner browser badge polling, fresh query defaults and outage backoff, non-overlapping payment sync (E-R01-POLLING-20261208). Deploy and measure query volume/CU-hours; polling still prevents scale-to-zero. Owner confirms both deployed release recoveries: Shea & Bloom resolved/booked; Kainos resolved/already_booked with legacy_operation_linked=true (E-T03-014). Refresh merchant payout status, then verify a post-recovery payout request and bank receipt; no additional bank/KYC step is indicated. CI migration-isolation regression fixed and locally verified (E-R01-CI-20261208): 14 checks pass; await the next full CI broker-shard run. Release-review recovery has local regression and owner-reported deployed-account evidence (E-T03-013/014); post-recovery payout acceptance remains pending. Waitlist import/reconciliation, safe source storage/auth and truthful pending-rebate UI locally verified (E-T03-012). Deploy c01w20261207 and updated waitlist/backend/frontend, then validate/import the private EC2 snapshot per runbook. Live rebate transfers remain blocked on company-wallet funding contract; provider release-notification and physical delivery acceptance remain separate. Earlier packing and signed sandbox intake evidence is retained. Git history remains unchanged.

Acceptance:

- [ ] Execute product/PP scenarios, negative access and all financial/stock invariants against exact release candidate. (pending)
- [x] Attach revision, environment, commands/results and explicit remaining gaps. (passed)
- [ ] Verify real partner sandbox/contract behaviour separately from stubs. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: docs/readiness/r01-coverage.json, docs/readiness/r01-coverage.md, scripts/check_release_coverage.py, docs/readiness/partner-acceptance-plan.md, compose.dev.yaml, verification/test_compose.py, docs/readiness/r01-findings.md, docs/implementation/evidence/r-01-local-review-2026-11-08.md, docs/implementation/evidence/r-01-source-snapshot-2026-11-08.json, frontend:app/messages/page.tsx, frontend:e2e/web-quality.spec.ts, docs/implementation/evidence/r-01-guest-conversations-2026-11-08.md, docs/implementation/guest-conversations.md, verification/test_guest_conversations.py, frontend:e2e/guest-conversations.spec.ts, api/modules/pricepal/ledger_purchases.py, verification/test_local_purchase_history.py, docs/pricepal/local-purchase-history.md, verification/test_store_availability.py, frontend:components/store/physical-hours.tsx, frontend:lib/store-hours.ts, docs/implementation/evidence/r-01-store-availability-2026-11-09.md, api/modules/commerce/pickup_hours.py, verification/test_pickup_hours.py, frontend:components/store/hours-editor.tsx, frontend:components/modal/modal.tsx, frontend:e2e/keyboard.spec.ts, docs/implementation/evidence/r-01-keyboard-dialogs-2026-11-11.md, frontend:components/ui/select.tsx, frontend:components/ui/dropdown.tsx, frontend:e2e/shared-controls.spec.ts, frontend:docs/components/shared-controls.md, frontend:components/ui/inline-alert.tsx, frontend:components/ui/confirmation-dialog.tsx, frontend:components/ui/toast-viewport.tsx, frontend:lib/feedback.ts, frontend:docs/components/feedback.md, verification/test_december_review.py, api/v1/database/migrations/versions/d02s20261205_store_slugs.py, frontend:e2e/review-fixes.spec.ts
Evidence: E-R01-001, E-R01-002, E-R01-003, E-R01-004, E-R01-005, E-R01-006, E-R01-007, E-R01-008, E-R01-CI-20261208, E-R01-POLLING-20261208

### R-02

**Capacity, failure and sustained-load verification**

Repositories: backend, frontend. Requirements: TST-*, OBS-*, OPS-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Configurable per-process PostgreSQL pool limits, real exhaustion/stale-socket/error recovery and connection-budget guide validated; 1364-test full regression plus 40 final focused checks passed. Production workload/SLO, dispatcher throughput, actual broker saturation, representative shared-resource/connection costs and managed/provider/independent operations acceptance remain open under R-01/DEC-07.

Acceptance:

- [ ] Measure agreed load/SLOs, connection/concurrency limits and queue isolation. (pending)
- [ ] Demonstrate dependency outages, worker restarts, reindexing and missed-message recovery. (pending)
- [ ] Record capacity, costs and remaining operational risks. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: scripts/reliability_probe.py, verification/test_reliability_probe.py, api/infrastructure/identity/http.py, verification/test_broker_delivery.py, verification/test_payment_stock_coordination.py, scripts/reliability_mixed.py, verification/test_reliability_mixed.py, scripts/reliability_database.py, verification/test_reliability_database.py, scripts/reliability_resources.py, api/infrastructure/jobs/topology.py, api/infrastructure/jobs/broker.py, api/infrastructure/worker.py, docs/operations/worker-queues.md, api/infrastructure/jobs/routing.py, api/infrastructure/jobs/publication.py, api/infrastructure/jobs/pump.py, verification/test_outbox_fairness.py, api/infrastructure/jobs/monitoring.py, api/infrastructure/telemetry.py, ops/observability/dashboards/outbox.json, scripts/verify_outbox_collector.py, verification/test_outbox_monitoring.py, api/infrastructure/jobs/models.py, api/infrastructure/jobs/service.py, api/v1/database/migrations/versions/r02a20261112a_outbox_lane_indexes.py, scripts/profile_outbox_queries.py, scripts/verify_outbox_index_migration.py, verification/test_outbox_query_plans.py, verification/test_queue_backpressure.py, api/v1/database/db.py, verification/test_database_pool.py, docs/operations/database-capacity.md
Evidence: E-R02-001, E-R02-002, E-R02-003, E-R02-004, E-R02-005, E-R02-006, E-R02-007, E-R02-008, E-R02-009, E-R02-010, E-R02-011, E-R02-012, E-R02-013, E-R02-014, E-R02-015

### R-03

**Security assessment and remediation**

Repositories: backend, frontend. Requirements: SEC-*, AUTH-*, TST-*.

Scenarios: Foundation / cross-cutting checks..

Next action: Issue 7/8 scoped engineering acceptance and deployed session/logo fixes are retained. Payluk capability/policy answers are recorded in E-C02-038 with active integration under C-02; do not keep answered questions as generic security blockers. Continue independent assessment, administrator branch protection, actual Google consent/legacy-link review and R-01/DEC-07 operations evidence. Shipbubble signed callback acceptance remains separate. CI repair E-R03-021: hosted four-shard verification passed 2,644 tests (four original skips), slowest shard 5m27s. Stage-only cache refresh still reused old runtime packages; per-run/per-attempt base cache keys now invalidate descendants. Follow-up 41bbdc2 passed image scanning and development deployment in run 47107037990; total elapsed about 11m40s. Continue the remaining independent security/release acceptance work. December frontend credential file is removed from tracking and ignored; owner must rotate any real demo-account passwords. Old-history cleanup requires coordinated branch/tag rewriting and clone cleanup; current-file removal does not revoke exposure. Admin review 7 December: startup import and conflicting migration heads repaired under E-R03-022; remaining admin findings are tracked in the subsequent E-R03-023 repair evidence. Do not treat the admin application as accepted. Dedicated admin follow-up to 9f5cf08/755842f has local acceptance under E-R03-023: 89 distinct backend cases, populated staff migration, 12 admin and 16 Frontend browser cases, permission/build/audit checks. Separate staff sessions/CSRF now cover the assigned support workspace. Deploy Backend migrations through a01r20261207, admin and Frontend together, then verify hosted staff onboarding. Financial holds remain held; no manual provider-finality override. Independent assessment, branch protection, operational and provider/live acceptance remain separate. Follow-up CI repair E-R03-024 passed replacement hosted run 47840386458 verification: 2783 passed, four existing skips, all four database-restore rehearsals and candidate image security checks. Scanned image publication and EC2 deployment/health checks also passed in that run. Independent launch/security/provider gates remain unchanged; local private-schema restore/search limitations are explicitly documented. PR36 native-auth and merchant-default fixes are implemented with focused local PostgreSQL/Redis verification; see docs/implementation/pr36-mobile-review-fixes.md. Hosted CI, measured pipeline duration and native-device/provider acceptance remain pending; do not mark these deployment steps verified from local checks.

Acceptance:

- [ ] Complete scoped security baseline and independent assessment of release candidate. (pending)
- [ ] Retest consequential fixes and disposition findings under launch rules. (pending)
- [ ] Verify no private fields/credentials reach buyer/cache/search/telemetry. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: docs/security/r-03-engineering-baseline-2026-11-12.md, requirements-security.in, requirements-security.txt, .github/workflows/build.yaml, requirements.txt, requirements-dev.txt, api/modules/media/service.py, verification/test_search_media.py, frontend:.github/workflows/build.yaml, frontend:package-lock.json, frontend:e2e/baseline.spec.ts, frontend:docs/security/dependency-scanning.md, frontend:scripts/eslint-project-service.test.mjs, api/modules/catalog/service.py, verification/test_public_catalog_security.py, docs/security/r-03-catalog-boundaries-2026-11-12.md, api/modules/conversations/service.py, api/modules/offers/service.py, verification/test_conversation_security.py, docs/security/r-03-conversation-boundaries-2026-11-12.md, api/modules/commerce/human_decisions.py, verification/test_financial_security.py, docs/security/r-03-financial-boundaries-2026-11-12.md, api/infrastructure/diagnostics.py, api/infrastructure/identity/boundary.py, verification/test_diagnostic_security.py, docs/security/r-03-diagnostic-cache-boundaries-2026-11-12.md, docs/security/r-03-frontend-boundaries-2026-11-12.md, frontend:app/api/locations/route.ts, frontend:lib/server/backend.ts, frontend:lib/backend-url.ts, frontend:lib/session-transport.ts, frontend:scripts/backend-url.test.mjs, frontend:scripts/session-transport.test.mjs, docs/security/r-03-workflow-actions-2026-11-12.md, .github/workflows/build.yaml, .github/dependabot.yml, scripts/check_ci_actions.py, requirements-ci.txt, verification/test_ci_security.py, frontend:.github/workflows/build.yaml, frontend:.github/dependabot.yml, frontend:scripts/check_ci_actions.py, frontend:requirements-ci.txt, frontend:docs/security/workflow-actions.md, .github/workflows/build.yaml, .gitleaksignore, scripts/security_scan.py, scripts/security-tools.json, scripts/verify_security_canary.py, verification/test_security_scanners.py, verification/test_ci_security.py, frontend:.github/workflows/build.yaml, frontend:scripts/security_scan.py, frontend:scripts/security-tools.json, frontend:scripts/verify_security_canary.py, frontend:docs/security/secret-image-controls.md, frontend:docs/security/workflow-actions.md, docs/security/r-03-secret-image-review-2026-11-13.md, docs/security/credential-removal-2026-11-13.md, docs/security/secret-image-controls.md, Dockerfile, .github/workflows/build.yaml, .github/dependabot.yml, docs/operations/runtime-images.md, frontend:Dockerfile, frontend:.github/workflows/build.yaml, frontend:.github/dependabot.yml, frontend:docs/security/runtime-images.md, docs/security/r-03-runtime-images-2026-11-13.md, docs/security/r-03-worker-recovery-2026-11-13.md, docs/operations/runtime-images.md, docs/security/upstream-review-2026-11-17.md, verification/test_identity_http.py, verification/test_discovery_location_review.py, verification/test_media_configuration.py, frontend:e2e/upstream-review.spec.ts, .github/workflows/deploy-integration.yaml, ruff-security.toml, docs/security/devsecops-pipeline-2026-11-25.md, docs/security/google-explicit-linking.md, docs/implementation/evidence/devsecops-and-google-linking-2026-11-25.md, api/infrastructure/identity/oauth_links.py, api/v1/database/migrations/versions/r03a20261125b_oauth_link_intents.py, verification/test_google_linking.py, frontend:.github/workflows/deploy-worker.yaml, frontend:scripts/delivery_workflow_test.py, frontend:components/auth/GoogleLinkConfirmation.tsx, docs/security/store-logo-references-2026-11-25.md, api/v1/database/migrations/versions/r03b20261125c_stable_store_logos.py, docs/implementation/upstream-review-status.md, docs/implementation/evidence/documentation-tracker-review-2026-11-25.md, verification/test_ci_shards.py, api/v1/database/migrations/versions/a01m20261207_merge_admin_waitlist.py, verification/test_migration_head.py, docs/implementation/evidence/admin-startup-migration-2026-12-07.md, api/modules/admin/commands.py, api/v1/database/migrations/versions/a01s20261207_admin_safeguards.py, api/v1/database/migrations/versions/a01r20261207_audited_release_retry.py, verification/test_admin_boundaries.py, verification/test_admin_recovery.py, docs/implementation/evidence/admin-review-repairs-2026-12-07.md, verification/test_admin_payout_recovery.py, docs/implementation/evidence/backend-ci-admin-followup-2026-12-07.md, docs/implementation/pr36-mobile-review-fixes.md
Evidence: E-R03-001, E-R03-002, E-R03-003, E-R03-004, E-R03-005, E-R03-006, E-R03-007, E-R03-008, E-R03-009, E-R03-010, E-R03-011, E-R03-012, E-R03-013, E-R03-014, E-R03-015, E-R03-016, E-R03-017, E-R03-018, E-R03-019, E-R03-020, E-R03-021, E-R03-022, E-R03-023, E-R03-024

### R-04

**Restore, migration/rollback and incident rehearsals**

Repositories: backend, frontend. Requirements: OPS-*, TST-*.

Scenarios: Foundation / cross-cutting checks..

Next action: E-R04-001 locally verifies consistent-snapshot dump/restore into a disposable quarantined database: all 173 tables/638 rows and logical schema matched, 745557-byte archive, 0.195 s backup/0.992 s restore/1.923 s total, target removed. Retained jobs/deadlines/crypto and uncertain courier submission fences, changed-rule detection and failure/source cleanup pass; 48 regression checks plus final 29 CI checks passed (overlap). CI now runs the standalone rehearsal and retains only aggregate JSON; hosted execution is pending. Continue release/schema/in-flight-job compatibility, rollback/emergency controls, managed backup/PITR and realistic recovery/provider reconciliation; assign actual operational owners and validate the proposed 15-minute RPO/one-hour RTO. Full R-04/G-06 remains open.

Acceptance:

- [ ] Restore a backup and validate data, jobs and external-operation reconciliation. (pending)
- [ ] Rehearse migration compatibility, staged rollout/rollback and emergency controls. (pending)
- [ ] Demonstrate incident alert routing and support/engineering response ownership. (pending)

Verification plan:

- Run the relevant isolated integration and negative-path checks; attach exact commands, revision and results.

Implementation references: verification/database_restore.py, scripts/rehearse_database_restore.py, verification/test_database_restore.py, docs/operations/database-recovery.md, docs/implementation/evidence/r-04-local-restore-2026-12-02.md, .github/workflows/deploy-integration.yaml, verification/test_durable_jobs.py
Evidence: E-R04-001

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

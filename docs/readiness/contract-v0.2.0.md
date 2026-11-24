# Testing, security, and launch-readiness contract

Version: 0.2.0  
Date: 2026-10-19  
Status: Required implementation workstream; release evidence pending

Companions: [product v0.5.0](../product/specification-v0.5.0.md),
[architecture v0.5.0](../architecture/design-v0.5.0.md),
[observability](../observability/contract-v0.1.0.md), and
[implementation plan](../implementation/plan-v0.2.0.md).

This contract defines how readiness will be demonstrated. It is not a security
certification, completed audit, or guarantee of zero risk. Foundations can be
implemented while provider-dependent decisions remain open, but production gates
cannot be marked passed without evidence.

## 1. Definition of done for every implementation slice

An implementation slice is complete only when it has:

1. Product requirement/scenario IDs and explicit accepted command semantics.
2. Correct authorization, typed public/private contracts, and provider boundaries.
3. Appropriate unit, integration, failure and concurrency checks for its risks.
4. Migration/backfill/compatibility design where data changes.
5. Audit/observability coverage, actionable failure behaviour, and documentation.
6. Secret/sensitive-data checks and relevant dependency/security checks.
7. Recorded evidence tied to the exact source revision and environment.

Do not infer correctness from coverage percentage, successful compilation, a
green health endpoint, one happy-path test, or a mocked payment API alone.
Tests accompany implementation now that product requirements are established.

## 2. Test layers and environments

| Layer | Required purpose | Recommended starting tooling / boundary |
| --- | --- | --- |
| Domain/unit | Policies, transitions, defaults, permissions, money/quantity calculations | pytest; deterministic clocks and controlled randomness |
| Property/invariant | Allocation conservation, rounding, boundaries, legal transitions, idempotency | Property-based checks where valuable; Hypothesis is a proposed tool, not installed by this contract |
| Database integration | Real schema, constraints, locking, rollback, ledger and outbox | Isolated PostgreSQL databases; SQLite does not substitute for PostgreSQL semantics |
| Infrastructure integration | Actual Redis/RabbitMQ/Elasticsearch, worker acknowledgements, projections, expiry/recovery | Compose test services and isolated namespaces/queues/indexes |
| Provider contract | Payload/signature/capability mapping, errors, duplicates, timeouts | Adapter fixtures plus chosen-provider sandbox; no claim of production capabilities from a stub |
| Frontend component | Forms, cards, state/error/permission behaviour and accessibility | React Testing Library with the chosen Jest setup or a reviewed alternative |
| Browser end-to-end | Guest continuity, storefront boundaries, negotiation, purchase and support journeys | Playwright proposed; real application and local supporting services |
| Performance/soak | Workload, queue growth, resource limits, slow dependencies and recovery | k6 or Locust proposed; measured representative workload |
| Security | Authorization, attack cases, scanners, privacy and independent assessment | ASVS mapping, static/dependency/secret scanning, dynamic testing, penetration test |

Tests use synthetic data and test-only credentials. Default commands cannot mutate
production databases, send real money, email customers, or access production media.
Require explicit isolated environment selection for provider/load/failure tests.
Control fake clocks; do not wait days to test business deadlines.

Mocks test the adapter contract, not the provider's actual custody, settlement,
coverage, or regulatory suitability. Verify those separately before launch.

## 3. Mandatory business and financial invariants

| ID | Invariant and required evidence |
| --- | --- |
| INV-01 | Buyer, merchant, guest, support, job and realtime access cannot cross authorized store/participant boundaries. Test reads, writes, attachments, exports and subscriptions. |
| INV-02 | Private minimums, exception thresholds, banking data and credentials never enter buyer HTML/JSON, public search/CDN caches, public model generation, analytics or ordinary logs. Test canary values, not real secrets. |
| INV-03 | PricePal cannot grant authority, accept below minimum, change merchant permissions, or treat ambiguous text as an approved commitment. Seller exceptions stay scoped and attributable. |
| INV-04 | Explicit card acceptance references a current authorized offer version; retries cannot duplicate agreements/reservations/orders. |
| INV-05 | Stock and exact unit conversions conserve quantities; reservations/expiry/payment cannot allocate one physical unit to two confirmed fulfilments. The payment-before-stock recovery path must be agreed and tested. |
| INV-06 | Amounts reconcile from provider payment through order/item quantities, fees, holds, releases, refunds and payouts. Journals balance; no floating-point money or silent rounding loss. |
| INV-07 | Duplicate/out-of-order provider events cannot duplicate credit, refund, payout, stock movement or business outcomes. Signature and amount/reference checks precede state changes. |
| INV-08 | Disputed item quantities remain held; unaffected quantities can progress. A release and dispute racing at a deadline cannot both consume the same allocation. |
| INV-09 | Payout requests cannot exceed available proceeds, bypass the approved provider-specific verification policy (bank resolution and confirmation for launch Payluk), or spend funds earmarked by a concurrent payout. Timeout does not justify blindly resending a transfer. |
| INV-10 | Verified handover starts receipt clocks; expected delivery, seller status updates and pickup readiness cannot release money. Return and support-review clocks remain distinct. |
| INV-11 | Every required authoritative change and its audit/outbox records commit together or roll back. Telemetry outage is independent of this durability. |
| INV-12 | Learned behaviour, advertising, untrusted content and conversation-model output cannot override policy or expose another store's customer history. |

Run concrete scenarios from the PricePal and product specifications and add
regressions for every corrected consequential defect. Prioritize invariants over
tests that merely repeat the code's current implementation.

## 4. Concurrency and recovery scenarios

Before release, demonstrate:

- Competing last-item payments/reservations; shared bulk inventory and fractional units.
- Simultaneous card acceptance, stale offer changes, controller takeover, and AI
  completion from an obsolete controller epoch.
- Cancellation versus dispatch, reservation expiry versus consumption, release
  versus dispute, and support/return deadlines versus incoming evidence.
- Outbox publish succeeds but marking it published fails; broker redelivery and
  worker death after effect but before acknowledgement.
- Provider accepts payout/refund but request times out; delayed duplicate webhook,
  malformed signature, missing events and reconciliation recovery.
- Redis loss/restart, RabbitMQ interruption, Elasticsearch downtime/stale index,
  full reindex/cutover, and failed deletion/invalidation events.
- Collector/log/export outage without blocking business commands or losing audits.
- Database connection exhaustion, process restart, graceful shutdown, migration
  compatibility with in-flight jobs, and restored backup reconciliation.

Record expected safe intermediate states, retry limits, remediation and the
authoritative source used to resolve uncertainty. A failure test is not passed
merely because the process eventually becomes healthy.

## 5. Security verification baseline

Map applicable controls to a specific OWASP ASVS release selected at kickoff.
**Proposed target:** Level 2 as the baseline with additional controls selected for
financial/admin/AI risks. Record applicability, tests, evidence and accepted gaps;
do not claim ASVS compliance without verifying the selected scope.

Threat-model trust boundaries: browser/guest, buyer, store owner, platform support,
API/worker, database, broker, search, object storage/CDN, model provider, payment
partner, delivery providers, webhook endpoints and observability destinations.

Required coverage includes:

- Authentication, strong password handling, verified recovery, account enumeration
  controls, session/token expiry and revocation, social-login state/redirect/account
  linking, CSRF/CORS, and secure cookie/deployment behaviour.
- Server-side authorization for every object and sensitive action. Support/admin
  access is least-privilege, strongly authenticated and audited. Require MFA for
  privileged accounts before production.
- Injection, SSRF, XSS, path traversal, unsafe deserialization, mass assignment,
  replay, malicious redirects, webhook spoofing and request/resource exhaustion.
- Upload type/content/size checks, private evidence delivery, image processing,
  malware-handling policy, and no public leakage of KYC/bank/dispute documents.
- AI prompt injection, forged seller authority, extraction of pricing/context,
  malicious product/competitor content, tool abuse, output validation, bounded
  model cost/concurrency and secure fallback when interpretation is uncertain.
- Secret storage/rotation, log redaction, encryption/TLS, service identities,
  dependency/container scanning, image provenance/SBOM, and private admin ports.
- Payment/beneficiary changes and high-risk support actions need appropriate
  reauthentication, separation of duties or reviewed compensating controls. Exact
  operational roles/approval thresholds remain to be assigned.
- Abuse controls for guest/session creation, messaging, offers, codes, search,
  uploads, verification, reviews/likes, notification sends and expensive model calls.

Arrange an independent penetration test before broad real-fund launch. Scope must
include API object authorization, merchant/support workflows, AI boundaries and
financial abuse, not only automated website scanning. Retest consequential fixes.
Do not test third-party infrastructure without its authorization.

## 6. CI/CD and supply-chain gates

Recommended gates by stage:

| Stage | Required checks |
| --- | --- |
| Pull request | Formatting/lint/type checks for changed code, domain/security regressions, relevant integration tests, migration review, dependency/secret scanning and contract checks |
| Main integration | Full agreed critical integration/browser suite, worker/search recovery cases, build/lockfile consistency, artifact and container scans |
| Release candidate | Isolated staging acceptance, performance/failure runs, reconciliation, restore/rollback rehearsal, external capability evidence and security review |
| Production rollout | Approved exact artifact/config, health/synthetic checks, staged rollout, alert routing and monitored rollback/containment |

Pin dependencies and images; install from reviewed lockfiles. Keep development,
test, staging and production data/credentials isolated. Use least-privilege CI
tokens and secret injection, not `.env` artifacts or image-baked secrets.

Never deploy an untrusted pull request with production provider credentials. Review
the existing workflow's environment-artifact handling and branch/event permissions
before treating current CI as a safe deployment pipeline.

Migration and worker schema/message compatibility are release concerns. Prefer
additive/expand-and-contract changes and reversible application rollouts; backing
out an application version must not assume destructive database downgrades are safe.

No unresolved critical security finding may pass launch. High findings need a fix
or explicit accountable, time-bound risk acceptance with scope and mitigation;
financial/authorization blockers cannot be waived casually. Maintain lower-severity
work as an owned backlog. Record tool/advisory dates; a zero runtime audit is not
proof of total application security.

## 7. Operations, privacy and customer readiness

- Select and verify production financial custody/holding, partial allocations,
  refund/payout and applicable verification capabilities (Payluk bank resolution/confirmation for launch) plus nationwide delivery serviceability.
  Validate actual contracts and applicable Nigerian obligations with qualified
  advisers. Do not infer licensing exemption from terminology or an adapter.
- Inventory data categories, lawful processing/notice needs, processing vendors,
  retention/deletion, access/export procedures and store-private boundaries.
- Confirm refund/return, cancellation, delivery/pickup, verification, complaints,
  privacy and terms policies are consistent with the implemented flows.
- Provide support coverage, escalation owners, evidence review procedures,
  communication templates and capacity before accepting orders needing them.
- Check mobile/low-bandwidth and accessibility journeys, including keyboard,
  focus, screen-reader labels, offer cards, error recovery and status announcements.
- Configure email SPF/DKIM/DMARC, channel consent, push subscriptions, delivery
  failure handling, DNS/TLS renewals, provider quotas and cost/budget alerts.
- Set backup cadence and recovery objectives. Actually restore data, validate
  integrity, recover missed jobs and reconcile external transfers before traffic.
- Define incident severity/ownership, customer communication, on-call escalation,
  audit preservation, post-incident review and vendor contacts.
- Design scoped emergency controls for new payments, payouts, automated offers,
  integrations and queue consumption. Pausing work must preserve obligations,
  avoid duplicate transfers, show truthful status and support safe recovery.

## 8. Launch gates and evidence register

All gates below start **pending**. Prior development checks can be attached as
limited evidence; they do not mark future requirements complete.

| Gate | Exit evidence | Accountable role to assign |
| --- | --- | --- |
| G-01 Product correctness | Critical product/PricePal scenarios and invariants pass against release candidate | Product + engineering |
| G-02 Data/financial integrity | Exact allocations, concurrency, idempotency and reconciliation demonstrated with partner arrangement | Financial integration lead + operations |
| G-03 Security | ASVS/threat-model evidence, required scans, independent assessment/retest and reviewed residual findings | Security owner |
| G-04 Provider/legal readiness | Holding/refunds/payout/provider-specific verification and delivery evidence, contracts and relevant advice | Product owner + provider/legal owners |
| G-05 Performance/reliability | Agreed workload/SLO results, queue isolation, outage/recovery tests and cost/capacity limits | DevOps/SRE + engineering |
| G-06 Disaster recovery/release | Successful restore, migration compatibility, rollout rollback and external-operation reconciliation rehearsal | DevOps/SRE + data owner |
| G-07 Observability/response | Dashboards, actual alert firing/routing, runbooks, incident exercise and named responders | Operations + service owners |
| G-08 Customer/privacy readiness | Support staffing/procedures, accurate policies, accessibility/mobile checks and notices | Product/support/privacy owners |

Roles are placeholders until a real person accepts responsibility. For each gate
record: status, owner, requirement/scenario IDs, test/report reference, source
revision, artifact digest, environment, execution time, result, residual risk,
expiry/retest trigger, and sign-off. Do not store bank details, raw private evidence,
credentials or unrestricted penetration-test reports in Git.

Suggested evidence IDs: `E-<gate>-<sequence>`. Evidence status is pending, passed,
failed or accepted-risk; accepted-risk needs an accountable reviewer and deadline.
Gate status must not turn green because a document exists.

## 9. Current baseline and immediate backlog

Recorded in the [dependency upgrade record](../maintenance/dependencies-2026-10-19.md):
13 focused backend checks, fresh migrations, frontend type/build/startup and
point-in-time runtime dependency audits passed. Frontend has no test suite yet;
18 lint errors and 24 development-tool advisories remain recorded. Address or
explicitly disposition them before enforcing a clean launch gate; do not disable
checks, force incompatible downgrades, or call the entire application secure.

Immediate work includes threat modelling, isolated fixtures, frontend/browser
test foundations, CI secret/artifact review, authorization boundary coverage,
baseline finding triage, and instrumentation acceptance checks. Provider capability
and production operational evidence remain pending.

## 10. Prioritization and open decisions

Do foundation development now, with security/tests/telemetry in each slice. Gate
financial integration on its real provider protocol; do not invent a custody model
just to unblock code. Before production choose ASVS release/scope, CI/scanning and
test tooling, performance workload and formal SLO/RPO/RTO, review/sign-off owners,
support coverage, incident routing, penetration-test scope and launch rollout plan.

Version history: 0.1.0, 2026-10-19 — initial contract; no launch gate has passed
solely by creating this file and no runtime implementation is included.

Browser-auth update, 2026-10-19: version 0.2.0 requires
[the HTTP-only cookie contract](../security/browser-auth-v0.1.0.md) and AUTH-01–AUTH-06
in the identity batch, security tests and G-03 evidence. Cover CSRF/same-site sibling
origins, cookie attributes, revocation, OAuth, guest linking, SSR/realtime and
removal of localStorage bearer credentials. Existing authentication is not yet
migrated; foundation planning must include the deliberate cutover.

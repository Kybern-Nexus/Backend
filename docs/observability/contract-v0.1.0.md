# MartsPlaza application observability contract

Version: 0.1.0  
Date: 2026-10-19  
Status: Observability direction approved; detailed contract proposed for implementation review

Basis: [product baseline](../product/specification-v0.3.0.md),
[architecture](../architecture/design-v0.3.0.md), and
[frontend performance/SEO](../frontend/performance-seo-v0.1.0.md).

This specifies the signals every core workflow needs before release. It does not
claim that instrumentation, dashboards, collectors, or services are deployed.
Numerical targets, retention, sampling, and capacity settings are proposals until
validated. Existing request logs and Prometheus instrumentation are foundations,
not completion of this contract.

## 1. Signals and authority

| Signal | Purpose | Durable business authority? |
| --- | --- | --- |
| Distributed traces | Explain latency/failure across request, job, database, and provider boundaries | No; sampled diagnostics |
| Structured logs | Explain notable operational events with correlation and safe context | No; not a transaction log |
| Metrics | Aggregate availability, latency, throughput, errors, lag, saturation, and business outcomes | No; not a financial balance |
| Product events | Understand discovery, buying, and merchant experience | Authoritative server outcomes derive from committed records; analytics projections can lag |
| Audit records | Attribute protected business/admin actions and preserve provenance | Durable accountable record, alongside domain/financial records |

Financial allocation and ledger records remain the money authority. Losing a
sampled trace does not lose an agreement, audit event, scheduled obligation, or
financial instruction. Analytics and observability never decide a dispute or
recalculate balances from telemetry counters.

## 2. Instrumentation and deployment

Use OpenTelemetry instrumentation and OTLP export for FastAPI, Next.js server work,
Celery, and supported database/HTTP clients. Add manual spans for business steps
that generic HTTP instrumentation cannot identify. Use maintained semantic
conventions and record the instrumentation/schema versions used.

Applications export through an OpenTelemetry Collector. Business logic must not
contain a vendor's observability SDK or hardcoded export endpoint.

Development Compose includes:

| Service | Role |
| --- | --- |
| OpenTelemetry Collector | Receive/process/export OTLP; bounded buffers, filtering/redaction, resource metadata |
| Prometheus | Metrics collection/storage and alert rule evaluation |
| Loki | Structured log storage/query |
| Tempo | Distributed trace storage/query |
| Grafana | Correlated dashboards and investigation links |
| Alert routing | Prometheus Alertmanager or equivalent selected routing; notification destinations configured separately |

Define an explicit metrics path, such as Collector Prometheus exporter endpoints
scraped by Prometheus, rather than assuming every backend accepts every OTLP signal.
Validate actual supported receiver/exporter configurations during implementation.
Keep infrastructure exporters separate from application business instrumentation.

Production uses configurable managed destinations. Application instrumentation
stays the same where OTLP is supported; otherwise a Collector exporter bridges
the vendor protocol. Backend-specific log queries/dashboard definitions may need
adaptation: instrumentation portability does not imply every backend is identical.

Compose services use pinned compatible images, persistent development volumes,
health checks, explicit retention/resource limits, and private administration
interfaces. Use profiles/resource budgets if the complete development stack is
too heavy; full-stack verification must still exercise all required components.
Production replication, storage tiers, identity, network access, and disaster
recovery follow agreed SLO/RPO/RTO targets, not the single-node development layout.

## 3. Configurable boundaries and adapters

All connection endpoints, credentials, TLS/mTLS, regions, queue names, index aliases,
bucket names, timeouts, retry limits, OTLP protocols, sampling, and export settings
come from validated settings. Secret values never appear in error messages or
configuration dumps. Production credentials are injected, not baked into images.

Business interfaces cover search, payments, storage, delivery, notifications, model
access, and job publication. Provider SDK types/errors are translated inside
adapters. Rehosting the same protocol changes configuration. A different API may
require a new adapter and capability tests, but not changes to negotiation,
inventory, checkout, or dispute policy. Unsupported required capabilities fail
explicitly; no fake success or silent fallback with different financial semantics.

Suggested telemetry configuration surfaces include `OTEL_SERVICE_NAME`, resource
attributes, OTLP endpoint/protocol/headers, export timeouts, enabled exporters,
sampling policy, and redaction rules. These are proposed implementation settings,
not a promise that the current runtime already reads them. Browser-facing settings
must never contain backend export credentials or unrestricted telemetry tokens.

## 4. Correlation and trace propagation

- Use W3C Trace Context across trusted HTTP and RabbitMQ/Celery boundaries, with
  instrumentation bridging the actual message envelope and attempt lifecycle.
- Include service/environment/release metadata and safe operation context on spans
  and logs. Record trace ID/span ID in logs when present.
- Keep request ID, command/operation ID, event ID, causation ID, and workflow ID
  conceptually distinct. An external retry may have a new trace but the same
  idempotent business command.
- Inject trace context into outbox/message headers after validated handling; retain
  durable workflow references even when the originating trace is no longer stored.
- Link asynchronous attempts to producer context and the logical operation. Use
  linked traces for long-lived orders/disputes rather than a span lasting days.
- Record attempt number, queue role, processing outcome, and retry reason using
  bounded values. Preserve the original logical event ID across redelivery.
- Webhooks start a new trusted request trace, validate provider signatures, and
  link the verified operation reference. Do not treat arbitrary incoming context
  as trusted identity or copy internal baggage to every third party.
- Carry only allowlisted non-sensitive baggage. Never propagate bank details,
  buyer text, credentials, minimums, or authorization claims as tracing baggage.
- Browser trace headers need explicit origin/CORS handling and accepted ingestion
  controls. Do not broadly forward internal headers to external domains.

## 5. Structured logging

Use structured JSON, UTC timestamps, stable event names, severity, service,
environment, release, trace/span IDs where available, operation/event references,
outcome, and safe error classification. Use route templates, not query-bearing
request URLs. Log exceptions with scrubbed stack traces; raw exception messages
and provider responses can contain sensitive values and need filtering.

Suggested levels:

- DEBUG: bounded diagnostic detail, normally disabled in production.
- INFO: meaningful committed state transitions and service lifecycle.
- WARNING: recoverable degraded behaviour, unusual retries, rejected invalid actions.
- ERROR: failed operations requiring investigation after bounded handling.

Avoid logging every loop iteration, polling request, or repeated stack trace.
Deduplicate/rate-limit noisy error logs while preserving counts and an investigation
reference. Do not return internal logs or diagnostic exception details to buyers.

Request bodies, authorization/cookie headers, query tokens, SQL bindings, raw
model prompts/responses, and full provider payloads are excluded by default.
Normal redaction must occur before export, with Collector filtering as a second
layer rather than the only protection. Existing request-URL logging requires review.

## 6. Metric design and cardinality

Use counters for outcomes, histograms for durations/sizes, and gauges for current
backlog/resources. Record seconds/bytes/counts consistently and document each
metric's population. Instrument attempts separately from committed logical outcomes
so retries do not inflate business conversion or payout counts.

Allowed labels are bounded dimensions such as route template, method, status class,
operation type, approved outcome/reason code, queue role, adapter type, and channel.
Use a bounded configured model alias, not an arbitrary model string from a request.

Never use user/store/order/offer IDs, raw URLs, search text, exception messages,
timestamps, idempotency keys, or unbounded index names as metric labels. Keep needed
opaque IDs in access-controlled diagnostics, not metrics. Debugging one merchant
must not create a time series per merchant. Histogram exemplars can link permitted
trace context without turning it into a label.

Suggested domain names below are draft application metrics, not replacements for
standard HTTP/DB/messaging conventions. Final exported names and attribute mappings
must be checked against the actual OTel/Prometheus configuration to avoid duplicate
collection and conflicting histogram units.

## 7. Workflow instrumentation contracts

Each row specifies minimum instrumentation. Reuse common tracing/logging fields;
do not copy sensitive domain payloads into telemetry.

| Workflow | Trace boundaries | Safe events / metric families | Dashboard / actionable failure |
| --- | --- | --- | --- |
| API and identity | Edge/server request, auth/session validation, DB work, response | HTTP rate/errors/duration; login/session outcomes; pool usage/wait; rejected access counts | API latency/error budget, pool saturation, auth failure anomalies; distinguish expected invalid credentials from service failure |
| Store/catalog changes | Owner command, policy validation, DB commit/outbox, media job, indexing/invalidation | `catalog.product_published`, `inventory.external_sale_recorded`; validation outcomes, movement failures, outbox age | Publication flow and backlog; publication committed but projection/invalidation stalled |
| Discovery/search | SSR/API request, cache access, Elasticsearch query, rendering | Feed/search latency/errors, zero-result rate, cache hit rate, indexing lag, query timeouts | Search health and freshness; sustained timeouts or deletion/indexing drift, not one empty query |
| Conversation/PricePal | Message receipt, scoped context retrieval, interpretation/model call, engine evaluation, guarded commit, response delivery | Message/decision durations, model timeouts, token/cost estimates, clarification/handoff outcomes, unauthorized-action blocks | PricePal latency/cost/authority health; model backlog or generation failures; confidential pricing never exported |
| Seller takeover/review | Buyer consent, review creation, seller action, controller-epoch checks, handback worker | Review requested/responded/withdrawn; handoff/resume outcomes; stale-response suppression; overdue review/handback lag | Seller attention and handoff health; missed jobs or competing-controller events |
| Offer/acceptance | Offer version evaluation, summary preparation, explicit acceptance, state/stock guards | Summary shown vs agreement committed, expired/stale rejection, duplicate-command detection, acceptance duration | Negotiation funnel and correctness; accepted-state disagreement or authority invariant failures |
| Cart/guest linking/checkout | Scoped cart access, identity link, term/quote/stock validation, order commit, provider initiation | Cart additions, checkout start, validation/stock conflict, order committed, abandoned-checkout projection | Checkout funnel and failure reasons; errors split by application, provider, stock, and user choice |
| Payment verification | Webhook/API entry, signature/lookup, reference/amount checks, guarded allocation/ledger commit | Payment verified/failed, duplicate/out-of-order events, confirmation age, allocation mismatch | Payment health; unverified credit, stalled confirmation, reconciliation discrepancy |
| Fulfilment/handover | Quote/booking, provider event, ready/dispatched command, code verification, deadline creation | Dispatch/readiness/handover events; booking latency, invalid code attempts, overdue dispatch/collection | Fulfilment deadlines and provider failures; a business overdue order creates follow-up, not necessarily an engineer page |
| Reservation/release deadlines | Scheduled deadline claim, locked eligibility checks, movement/outbox | Reservation consumed/expired, receipt confirmed, release scheduled/committed; deadline execution lag, competing-state rejection | Worker punctuality and release safety; overdue eligible obligations, not completed-provider-transfer latency disguised as scheduler lag |
| Cancellation/retention | Request, dispatch pause, seller proposal, explicit buyer choice, refund eligibility | Cancel-now/wait/revised-deal outcomes, 24-hour deadline lag, dispatch-versus-cancel conflicts | Cancellation operations; dispatch after confirmed pause or unprocessed expiry |
| Disputes/support/review | Formal hold, evidence metadata access, escalation job, human decision, review submission, authorized resolution | Case opened/escalated/resolved, review accepted/rejected, hold transitions, unresolved age | Support backlog and hold integrity; funds moved under active hold is an invariant incident |
| Returns/refunds | Return handover, seller confirmation, three-day job, beneficiary verification, partner operation/reconciliation | Return confirmed/issue raised, refund requested/processing/confirmed/failed, refund age | Refund backlog, return deadlines, unknown provider outcome; no duplicate transfer retry after timeout |
| Seller payouts | KYC/bank eligibility, available-fund earmark, provider instruction, confirmation/reconciliation | Payout requested/rejected/processing/paid/failed, available-fund conflicts, provider latency and age | Payout safety and processing backlog; amount/ledger/provider mismatch |
| Notifications | Domain event → recipient-safe projection → channel attempt → provider outcome | Channel accepted/delivered/failed where actually known, retry count, processing age, push opt-in/subscription health | Channel latency/failure; do not equate provider acceptance with device delivery or user reading |
| Reviews/engagement | Verified-purchase check, review/follow-up/moderation commit, public aggregate update | Like/save/review submitted, eligibility rejections, moderation outcomes, aggregate lag | Reputation/engagement health; duplicate review or stale aggregate issues |
| Frontend/media | Navigation, server render, client errors, API calls, image/video requests | LCP/INP/CLS, JS errors, failed requests, bundle/media bytes, media processing/cache latency | Real-user performance by bounded page/device groups; regressions and persistent failed asset loads |

Within each adapter, separate application wait, network/provider duration, timeout,
rate limiting, and verified provider outcome. Never classify all external failures
as user errors or exclude them from user-visible availability reporting.

## 8. Durable events and product analytics

Use a versioned event catalog with event ID, schema version, occurrence time,
producer/version, source operation, safe pseudonymous principal reference where
needed, and explicit scope. Event schemas allowlist properties. Product analytics
and operational telemetry have separate destinations, access controls, and retention.

Client events describe intent/interactions; server events describe committed
outcomes. For example, `checkout.started` is not `order.paid`, and clicking accept
is not an accepted agreement. Deduplicate durable outcomes by event/operation ID.
Derive business-success projections from committed domain/outbox records so a
lost browser event does not lose a sale from reporting.

Initial event families include:

- Product/store viewed, search/filter used, product liked/saved, cart item added.
- Negotiation started, offer issued, clarification, seller review requested,
  handoff, agreement accepted, offer expired, negotiation abandoned by a defined rule.
- Checkout started, order committed, payment verified, cancellation confirmed,
  verified handover, item proceeds released, payout confirmed, refund confirmed.
- Formal dispute opened, support review, resolution, review/follow-up submitted.

Avoid collecting raw search terms or conversation text by default; classifications
and aggregates should be sufficient for initial funnels. Private store negotiation
context must not become cross-store buyer targeting through a central event lake.
Store-scoped merchant analytics require the same ownership checks as other data.
Consent/notice requirements, identity linkage, retention, and deletion behaviour
must be decided before browser analytics production rollout. Session replay and
general recording of customer conversations are not approved defaults.

## 9. Audit records

Record an attributable actor/system principal, action, authorized scope, target
reference, previous/new state references, reason code, source command/event,
policy version, and timestamp for protected actions. Store relevant decision
references rather than duplicating secret content into every audit entry.

Required audited actions include merchant policy/private-boundary changes,
seller exceptions, explicit agreement acceptance, stock corrections, KYC/bank
changes, dispute holds/decisions/reviews, fund release/refund/payout instructions,
support evidence access, moderation, and replay/manual recovery operations.

Commit required audit records with their domain transaction. If that durable
business write cannot be safely recorded, reject/roll back the command rather than
silently omitting its accountability. This is distinct from a Loki/Collector
outage, which must not block shopping or payment processing. Corrections preserve
history; ordinary admins must not silently edit/delete financial/audit records.

## 10. Dashboards and alert routing

Required dashboard groups:

1. User journeys: browsing → negotiation/fixed-price checkout → paid order → handover.
2. API/DB/Redis: latency, error/saturation, connection budgets, resource health.
3. RabbitMQ/Celery/outbox: publish confirms, consumers, oldest age, retry/DLQ,
   worker capacity, unexported outbox age, recovery/replay progress.
4. PricePal: interpretation vs engine vs provider timing, authority blocks,
   handoffs, model cost estimates, and store-private diagnostic access.
5. Elasticsearch/CDN: queries, availability, projection lag, delete/rebuild status,
   cache hits and invalidation failures.
6. Finance: provider operations, held/available/restricted allocations, deadline
   lag, refund/payout age, and reconciliation discrepancies.
7. Fulfilment/disputes/support: overdue work, pending evidence/decisions, review
   windows, and operational follow-up queues.
8. Frontend and notification channels: Web Vitals, client errors, media delivery,
   opt-in and channel outcomes, send backlog.

Dashboard balance displays come from authorized financial read models, not a
sum of potentially sampled/retried telemetry events.

Alert policy:

- Page for actionable user-impact or safety failures: sustained unavailability,
  significant error-budget burn, stalled time-sensitive queues, verified financial
  inconsistencies, or a violated authority/hold invariant.
- Route ordinary merchant/support deadlines to product operations, not engineering
  on-call unless the scheduling/notification system itself is failing.
- Use warning/ticket severity for capacity trends, growing noncritical backlog,
  recurring dead letters, or missing expected reconciliation reports.
- Configure sustained conditions, minimum traffic, grouping, deduplication,
  dependency-aware inhibition, maintenance windows, escalation owners, and recovery
  notices. CPU alone is not a user-impact definition.
- Every alert has a runbook: impact, safe diagnostic queries, relevant dashboards,
  operation lookup/reconciliation, allowed mitigations, and escalation. Replaying
  financial jobs requires an audited, idempotent procedure, not blind resubmission.

## 11. SLI/SLO candidates — not yet approved launch commitments

| Candidate | Proposed starting target | Definition/review needed |
| --- | --- | --- |
| Core API availability | 99.9% over rolling 30 days | Eligible routes, expected validation responses, overload failures, dependency effects, synthetic vs user measurements |
| Non-AI API latency | p95 <= 500 ms under agreed load | Route classes, payload sizes, cold starts, external-service paths |
| Search response | p95 <= 750 ms | Workload, facets/geo, cache misses, end-to-end vs Elasticsearch duration |
| Catalog/search freshness | p95 <= 30 seconds | Source commit → indexed visible version; separate urgent unpublication policy |
| Ready background work | p95 starts within 10 seconds | Queue priority, excluding intentionally deferred jobs; oldest age still monitored |
| Deadline processing | 99.9% of eligible transitions within 60 seconds of due time | System scheduling lag, not partner bank-processing completion; holds/notice semantics |
| Browser experience | p75 LCP <= 2.5 s, INP <= 200 ms, CLS <= 0.1 | Representative mobile/network/page populations; see frontend contract |

Financial invariants (no double payout, no release under a valid hold, balanced
ledger) are correctness obligations, not acceptable error percentages. Alerts
detect their violation; they do not make an unreliable design safe.

Confirm workload assumptions, error-budget policies, hosting tiers, alert windows,
and RPO/RTO before adopting numerical commitments. A low-traffic launch needs
synthetic checks and age-based signals as well as percentage metrics.

## 12. Sampling, retention, privacy, and failure behaviour

Start with a configurable trace policy. Preserve useful error/slow-operation
samples within capacity; tail sampling needs correctly routed trace data and
Collector memory/latency budgets. No sampler guarantees complete error retention
under overload. Audit/domain outcomes remain durable independently.

Proposed planning defaults, requiring capacity/privacy approval: seven days of
diagnostic traces, fourteen days of ordinary operational logs, and thirty days of
metrics. Product-event and financial/audit retention are separate legal/business
decisions, not automatically these values. Private diagnostic access is restricted
and export/storage encryption must be configured.

SDK/export queues, Collector queues, log buffers, and disk persistence have explicit
limits and overflow behaviour. Export runs asynchronously with bounded timeouts;
on telemetry outage, degrade/drop bounded diagnostic data rather than consuming
unbounded memory or blocking requests. Surface dropped/export-failed counts and
monitor the monitoring path, including an external health/heartbeat check.

This bounded-loss rule does not apply to business obligations: PostgreSQL outbox,
financial allocations, audit writes, and scheduled deadlines must remain durable.
Business events cannot be silently discarded because the analytics destination is
offline. Reconcile/replay projections from their durable source.

## 13. Implementation and acceptance checklist

Before implementing each workflow, declare its spans, event schemas, metric
labels/units, private fields, audit requirements, dashboard links, alert ownership,
and failure/recovery cases in its command contract. Instrumentation is part of
that workflow's definition of done, not a final integration phase.

Acceptance checks include:

- Follow one synthetic checkout across API, outbox, broker, worker, provider stub,
  webhook, ledger/allocation, notification, and correlated logs without raw secrets.
- Verify context links across retries and delayed work without requiring a
  days-long trace or creating duplicate business outcomes.
- Force broker/worker/Collector/exporter outages; verify durable recovery and that
  telemetry failure does not prevent ordinary shopping/financial commands.
- Confirm queue-age/failed-job alerts, deadline lag, stale index/invalidation alerts,
  and reconciliation alarms fire and route to the correct owner.
- Seed test-only canary sensitive values in headers, query parameters, model
  context, bank fields, and exception paths; assert absence from public and
  diagnostic exports. Do not use real secrets as test markers.
- Exercise buyer/store boundary checks for context, dashboards, analytics, and
  dispute evidence; inspect both exported attributes and browser payloads.
- Confirm low-cardinality metric dimensions under high unique-user/order traffic.
- Validate production sampling/retention/export/credentials through configuration;
  application business logic contains no backend-specific monitoring dependency.
- Confirm durable audit records survive diagnostic retention expiry and trace
  sampling; verify accounting totals independently of metrics.
- Measure browser performance against declared populations and check that telemetry
  itself does not significantly inflate page weight or request latency.

Open decisions: exporter/backend hosting, compatible versions, browser ingestion
and consent, detailed event schemas, retention approval, formal SLOs/RPO/RTO,
on-call/support ownership, telemetry cost budgets, and runbook responsibilities.

Version history: 0.1.0, 2026-10-19 — initial observability contract, awaiting
detailed implementation review; no runtime instrumentation or infrastructure deployed.

# MartsPlaza implementation baseline

Updated: 2026-10-20.

These are the current contracts. Earlier versioned files remain historical; do
not implement an older recommendation when the current baseline supersedes it.

| Document | Current version | Purpose |
| --- | --- | --- |
| [Product specification](product/specification-v0.5.0.md) | 0.5.0 | Approved product scope, defaults, requirements and open dependencies |
| [Architecture](architecture/design-v0.5.0.md) | 0.5.0 | Modules, data/transaction boundaries, Elasticsearch, queue/cache, adapters and operational direction |
| [PricePal specification](pricepal/specification-v0.1.0.md) | 0.1.0 | Detailed two-layer bargaining rules and PP-01–PP-32 scenarios |
| [Frontend performance/SEO](frontend/performance-seo-v0.1.0.md) | 0.1.0 | Optimized media, CDN boundaries, public discovery and performance proposals |
| [Observability](observability/contract-v0.1.0.md) | 0.1.0 | Traces/logs/metrics/events/audit, dashboards, alerting and operational proposals |
| [Testing, security and readiness](readiness/contract-v0.2.0.md) | 0.2.0 | Test/security work, invariants, evidence requirements and production release gates |
| [Implementation plan](implementation/plan-v0.3.0.md) | 0.3.0 | Actionable foundation tasks and dependency-ordered delivery batches |
| [Implementation status](implementation/status.md) | Generated | Current readiness, dependencies, scoped work and completion evidence |
| [Tracker source/rules](implementation/tracking/README.md) | Schema 1 | Machine-readable progress and update procedure |
| [Browser authentication](security/browser-auth-v0.3.0.md) | 0.3.0 | HTTP-only cookies, CSRF, session lifecycle and bearer cutover |
| [Catalog precision/inventory](catalog/precision-and-inventory-v0.1.0.md) | 0.1.0 | Exact quantities/prices, merchant measures, publication and stock history |
| [Dependency upgrade record](maintenance/dependencies-2026-10-19.md) | 2026-10-19 | Existing runtime versions, completed limited checks, and baseline findings |

## Reading and precedence

1. Product decisions govern intended behaviour. The latest baseline incorporates
   later agreed clarifications; companion details remain applicable where consistent.
2. Architecture and implementation contracts specify how to build and verify that
   behaviour. Numerical proposals and explicitly open decisions are not silently
   treated as approved requirements.
3. PricePal and cross-product scenarios are acceptance targets, not current test
   results. Financial provider support, legal obligations, nationwide delivery and
   service availability cannot be inferred from application code or local stubs.
4. Readiness gates govern production approval. A plan, document, test count or
   running Compose stack does not establish launch readiness.

## Start here

Foundation implementation can begin with F-01–F-06 in the implementation plan.
Resolve provider-dependent decisions before their affected financial/delivery
integration, rather than delaying all work or inventing unsupported behaviour.
Maintain tests, privacy/security, telemetry, audits and failure recovery in each
slice. No runtime changes, task completion or production approvals are claimed
by the creation of these documents.

For day-to-day delivery, read the implementation status dashboard first and update
the JSON tracker after each slice. Historical baseline checks do not mark new
product tasks complete.

Configuration: [settings and provider boundaries](configuration/reference.md).

Verification: [harness guide](implementation/testing.md) and
[initial threat model](security/threat-model-v0.1.0.md).

Development services: [Compose profiles, budgets and operations](development/compose.md).

Background execution: [outbox, retry, replay and deadlines](implementation/durable-execution.md).

- [Diagnostics foundation and runbooks](implementation/observability.md): F-05
  settings, safe context propagation, metric meanings, dashboard, alert rules,
  bounded export, local outage checks and remaining workflow coverage.

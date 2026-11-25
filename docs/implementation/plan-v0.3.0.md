# MartsPlaza implementation roadmap

Version: 0.3.0  
Date: 2026-10-19  
Status: Dependency roadmap; current completion is in the generated status dashboard

Start with the [live progress dashboard](status.md). The authoritative delivery
records are [work-items.json](tracking/work-items.json), maintained under the
[tracking rules](tracking/README.md). This roadmap supersedes plan v0.2.0 for work
ordering; product/architecture decisions remain in the [document index](../README.md).

## 1. What this plan provides

- 32 scoped work packages, each with prerequisites, requirement/scenario links,
  acceptance items, verification plans, owner fields, evidence and next action.
- Explicit decision dependencies, separated from work dependencies; the current
  decision register lives in the tracker.
- A generated dashboard showing readiness without reading application code.
- Historically verified development foundations shown separately from completion
  of the new product. Historical bearer/localStorage authentication is not counted as
  completion of the now-implemented HTTP-only cookie requirement.
- Eight separate production gates. Engineering delivery alone cannot authorize
  release or establish provider/legal capabilities.

Statuses and completion evidence live in JSON, not duplicated manually in this
roadmap. Run the validator after every task/decision update. Documentation is a
baseline; its existence never marks a feature complete.

## 2. Dependency-ordered milestones

| Milestone | Work packages | Prerequisite / exit |
| --- | --- | --- |
| 1. Foundations | F-01 baseline/CI, F-02 settings/adapters, F-06 isolated tests/threat model, F-03 Compose, F-04 outbox/workers, F-05 observability | Verified foundation scope is retained in the tracker. Configuration/test boundaries precede Compose; worker durability precedes traced end-to-end execution when extending the system. |
| 2. Domain foundations | D-01 cookie identity/guest continuity/stores, D-02 variants/units/inventory, D-03 Elasticsearch/media, D-04 conversations/policy | Verified foundations and the affected session/unit/policy decisions; public/private and store boundaries enforced. |
| 3. Marts | P-01 authoritative engine, P-03 versioned offers/cards, P-02 conversation orchestration | Policy/conversation records first; authoritative offers before language integration. Model selection does not block deterministic engine work. |
| 4. Commerce | C-01 shared cart/per-store checkout, C-02 stock/payment coordination | Variant/terms/offer contracts; validated provider race protocol before claiming payment/stock safety. |
| 5. Transactions | T-01 ledger/allocations, T-02 fulfilment/handover, T-03 release/payouts, T-04 cancellations/disputes, T-05 returns/refunds | Actual financial/delivery capabilities and item/fee/deadline policy; invariants verified. |
| 6. Full experience | E-01 feed/storefronts, E-02 engagement/reviews, E-03 merchant workspace, E-04 support workspace, E-05 notifications, E-06 frontend/SEO, E-07 integration | Use each task's dependencies, not the row position. E-05 can start after identity/foundations while other domain work continues. |
| 7. Release evidence | R-01 critical acceptance, R-02 capacity/failures, R-03 security, R-04 restore/incident, R-05 launch review | Exact release candidate verified; G-01–G-08 with owners/evidence and separate release authorization. |

These are dependency groups, not a rigid waterfall. For example, search/media and
conversation/policy can progress independently after catalog foundations; delivery
contracts can progress after checkout while financial design is being validated.
A later-labelled task is eligible when its own prerequisites are satisfied.

Do not assign dates or completion percentages before estimating real work and
owner capacity. Task verification counts are bookkeeping, not a claim that equally
sized tasks or the same proportion of the product has shipped.

## 3. Historical first batch and first runnable outcome

1. **F-01:** review existing changes and baseline findings, inspect CI secret/artifact
   handling, and record an owned actionable finding register. Preserve current data.
2. **F-02 / F-06:** establish validated configuration/adapter interfaces alongside
   isolated verification, deterministic clocks and authorization/privacy fixtures.
3. **F-03:** pin and configure local PostgreSQL, Redis, RabbitMQ, Elasticsearch,
   application/worker/frontend and observability services with health checks,
   persistence, private admin access and measured profiles for the 8 GiB limit.
4. **F-04:** implement one durable synthetic command/outbox/broker/worker operation
   with duplicate/crash recovery and persisted deadline processing.
5. **F-05:** follow that operation in traces/logs/metrics and show safe behaviour
   during export failure. Publish diagnostic/runbook links as evidence.

This proves a working foundation before adding production money movements.
Provider endpoints, telemetry destinations and credentials remain configuration.
No real transfer, customer notification, destructive reset, production deployment
or import of existing hosted data is implied by foundation tasks.

## 4. Decisions at the right boundary

The dashboard lists the directly gated tasks for each decision. Engineering details
are resolved within their slice with a recorded rationale; do not ask the product
owner to choose every implementation parameter. Product/financial/legal choices
need an accountable decision and verified capabilities.

Financial partner custody and stock/payment coordination, fee allocations,
nationwide delivery evidence, model processing rules, cancellation/return/deadline
semantics, browser lifecycle, notifications, CDN integration and release ownership
remain explicit records. An open financial decision does not block all foundations;
a mock provider cannot resolve the corresponding production gate.

## 5. Definition of complete

For each task:

- Implement only its scoped deliverable, updating its linked command/data contracts.
- Record tests, negative/concurrency/failure cases, security/telemetry and migrations.
- Record implementation references and exact verification evidence with revision
  or working-tree snapshot, commands, environment, results and report location.
- Pass every acceptance item. All work prerequisites must be verified and relevant
  decisions resolved before the task itself becomes verified.
- Record the owner, update next action/current focus and regenerate the dashboard.

Use `implemented` when code exists but proof is incomplete. Use `blocked` with a
reason for an active obstacle; the dashboard separately computes prerequisite and
decision waits. Deferred work never satisfies a dependency. Do not silently reset
or omit previous evidence after a later change invalidates it.

Security, tests, observability, notifications and frontend performance belong to
relevant slices throughout. Their final integration tasks verify completeness,
not permission to defer them all to the end.

## 6. Tracking and change control

Follow [tracking/README.md](tracking/README.md). Preserve stable task IDs. When scope
changes, update requirements/decisions and dependencies before marking work complete.
New or split tasks receive new IDs with a recorded reason; preserve old history.
The validator checks cycles, references, planned coverage and completion evidence;
it cannot determine that an attached report is truthful or a product works.

Owners and sign-off remain explicit; do not invent assigned people or treat a
coding agent's report as the payment partner's legal/operational approval.

Version history:

- 0.1.0: initial batch outline.
- 0.2.0: mandatory HTTP-only browser session cutover.
- 0.3.0: machine-readable task/dependency/decision register, acceptance/evidence
  tracking, generated status dashboard, and clear milestone completion rules.

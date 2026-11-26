# MartsPlaza architecture design

Version: 0.5.0  
Date: 2026-10-19  
Status: Core architecture direction approved; detailed design and external dependencies remain open

Basis: [approved product baseline](../product/specification-v0.5.0.md) and
[PricePal contract](../pricepal/specification-v0.1.0.md).

The product owner approved the modular architecture, RabbitMQ/Celery durable
processing, Redis realtime/cache, a dedicated search engine, PostgreSQL/JSONB,
and frontend performance/SEO requirements. Detailed recommendations below are
not claims of implementation. Payment, delivery, regulatory, availability targets,
and provider selection remain explicit gates. This version supersedes v0.4.0;
the earlier document is preserved as historical context.

## 1. Main recommendation

Build a **modular monolith**, extending the existing FastAPI backend and Next.js
frontend. Use PostgreSQL as the authoritative application database, RabbitMQ with
Celery for durable asynchronous work, Redis for cache and realtime fan-out, and
a dedicated Elasticsearch deployment. Run independently scalable
API and worker processes from the same backend codebase. Use local equivalents
for development; prefer managed production services where appropriate.

This preserves one transaction boundary for stock, agreements, order allocations,
and financial records without distributed transactions between microservices.
Module ownership provides separation; separate services can be introduced later
when justified by operational needs.

Retain the two existing repositories. The frontend must use backend contracts,
not direct database SDKs. The existing frontend still needs removal of its old
database SDK/client references and reconciliation with current authentication,
guest-session, and storage APIs. Backend dependency removal does not imply that
this frontend work is already complete.

### Deployment responsibilities

| Component | Responsibility | Authority |
| --- | --- | --- |
| Next.js web application | Marketplace, merchant-exclusive storefront, conversation/offer UI, merchant workspace, support interface | Renders explicit public/authorized contracts; never determines prices or permissions |
| FastAPI application | Authenticated commands, queries, policy enforcement, transaction orchestration, provider webhooks, realtime access | Authoritative application commands |
| PostgreSQL | Application records, durable carts, stock positions, offers, orders, item allocations/ledger, deadlines/outbox, audit history, JSONB attributes/payloads | Durable authoritative application source of truth |
| RabbitMQ / Celery | Durable work routing, worker execution, retry and failed-job handling | Transport/execution; database commands still enforce authority and idempotency |
| Elasticsearch | Public product/store search, relevance, facets, and location queries | Rebuildable search projection; never checkout stock/price authority |
| OpenTelemetry / Collector | Portable traces, structured diagnostics, metrics, and controlled export to observability backends | Diagnostic signals; business/audit state stays durable in PostgreSQL |
| CDN / Next.js delivery | Public assets, optimized images, eligible public page/data caching | Explicit public cache policy; never private negotiation or financial authority |
| Redis | Cache, rate limits, realtime fan-out, optional short-lived coordination | Reconstructible; not sole record of money, stock promises, or deadlines |
| Worker process | Durable jobs, deadlines, notification delivery, provider requests/reconciliation | Executes the same guarded domain commands as the API |
| Financial partner | Payment acceptance, actual custody/holding, refunds, and bank disbursements | External financial source of truth, reconciled to local records |
| Delivery providers | Quotes, dispatch/tracking and qualifying handover events | External evidence validated against local orders |
| Object storage | Product media and access-controlled evidence attachments | Separate public media and private evidence access policies |
| Conversation model provider | Structured language interpretation and approved-response composition | No independent financial or pricing authority |

**Proposed:** durable PostgreSQL carts with Redis caching replace Redis-only carts
when guest linking and persistent multi-store carts are implemented. Conversation,
model-provider, notification, and hosting selections remain to be finalized.

## 2. Module boundaries and data ownership

| Module | Owns | Uses other modules for |
| --- | --- | --- |
| Identity/access | Users, guest principals, sessions, identity status, verified bank references, platform roles | Provider KYC status; store ownership checks |
| Stores/policies | Store identity, owner link, availability/hours, delivery settings, versioned defaults and product policy overrides | Identity eligibility and catalog references |
| Catalog | Products, variants, category attributes, media references, selling units and conversions | Store ownership, inventory availability |
| Inventory | Stock buckets, movements, reservations, committed quantities | Catalog unit definitions; orders/agreements as source references |
| Conversations | Buyer–store relationship, messages, source provenance, contextual facts, handoff events | Negotiation/order/dispute links; authorized context queries |
| PricePal decision engine | Rule evaluation, private decision records, offers, exception requests, scoped seller authority, agreement acceptance | Validated catalog, inventory, store policy and store-specific customer facts |
| Conversation orchestration | Intent interpretation, clarification, public response composition | Decision commands, permitted context projections, controller state |
| Commerce | Carts, store checkout sessions, order items, fulfilment snapshots, cancellation requests | Offers, stock, delivery quotes, payment initiation |
| Payments/proceeds | Provider operations, item allocations, append-only ledger, held/available amounts, payout/refund instructions, reconciliation | Orders, KYC, dispute decisions, handover evidence |
| Fulfilment | Delivery quotes/bookings, pickup readiness, tracking, handover proofs, return shipments | Orders, location settings, provider adapters |
| Disputes/support | Cases, affected quantities, evidence, proposed resolutions, support decisions and review windows | Financial holds, returns, store-conversation summaries |
| Discovery/reputation | Feed projections, search, likes, private saves, review threads, interests and personalization signals | Public catalog/store data and verified purchase eligibility |
| Notifications | Preferences, delivery attempts, push subscriptions, in-app notices | Committed events with recipient-safe projections |

A module may reference another module's identifiers, but must use its commands to
change that module's state. An order service must not directly overwrite a wallet
balance or stock counter. Modules share the database but expose explicit internal
interfaces instead of duplicating business rules.

Financial partner operations and internal proceeds records are distinct. Do not
model MartsPlaza's accounting ledger as evidence that MartsPlaza holds the money.

## 3. Data model foundations

### Identity and scope

- A unique owner-to-store constraint enforces one store per merchant at launch.
- Keep guest identity separate from merchant/customer identity verification.
- Model one conversation per store/customer relationship, including safe guest
  continuity. Linking a guest to an account must verify ownership, preserve
  provenance, and merge concurrent carts/conversation references without crossing
  store boundaries or duplicating accepted agreements.
- Every scoped query validates ownership or participant membership. Random IDs
  are not authorization. Clients and models cannot nominate their own trusted
  roles, merchant scope, financial permissions, or evidence visibility.
- Platform support access is explicit, restricted to relevant cases, and audited.
  First-release merchant ownership remains separate from platform staff roles.

### Product and inventory

| Entity | Important design fields / constraints |
| --- | --- |
| Product | Store, category, descriptive facts, publication status, policy defaults |
| Variant | Product, attribute combination, asking price, effective private minimum/policy reference, selling-unit configuration |
| Selling unit | Base unit, allowed increments/minimum, merchant-defined labels and exact conversion factors |
| Stock bucket | Variant/underlying inventory source, on-hand, reserved, committed quantities, version |
| Stock movement | Append-only source event, signed base quantity, reason, actor, external sale/restock/loss/correction reference |
| Reservation | Agreement, stock bucket, quantity, expiry, active/consumed/released status, idempotent source command |

Use exact decimal base quantities, not binary floating-point. Related pack sizes
may draw from a shared bucket only when a defined conversion says so; do not
silently deduct independently from duplicate representations of the same rice/oil.
Price/quantity rounding rules and precision remain a design decision.

### Offers and conversation continuity

| Entity | Important design fields / constraints |
| --- | --- |
| Conversation/message | Store, customer principal, author, timestamps, encrypted content, source links and visibility |
| Negotiation | Conversation, selected variant/quantity, lifecycle, current version, linked order context |
| Controller state | PricePal/seller/manual lock, last qualifying seller activity, controller epoch |
| Context fact | Store, buyer, source message/order, extracted value, confidence, confirmation state |
| Policy version | Merchant rules, defaults used, override provenance, effective dates |
| Private decision | Input references, policy/engine versions, action, private rationale, public-safe explanation facts |
| Offer version | Issuer/authority, immutable terms, issuance/expiry, supersession/invalidation, scoped seller exception if any |
| Seller review | Buyer consent to wait, request scope, status, seller response, withdrawal |
| Agreement | Offer version, explicit card-acceptance command, terms snapshot, expiry, reservation policy |

Controller, pending seller review, offer validity, agreement, fulfilment, payment,
and reservation status are separate dimensions. Avoid one overloaded status enum.
Do not infer a completed agreement solely from historical conversation text.

### Commerce and item-level proceeds

- One checkout creates one store order, containing multiple immutable order-item
  snapshots. The shared cart may contain many stores, but there is no combined
  multi-store payment in this release.
- Each item records variant/unit, quantity, agreement source, goods amount,
  allocated discounts/charges, fulfilment quantity, and applicable policy version.
- Item quantities need granular allocation records: two units in one line can
  have different disputed/returned/released quantities without refunding all units.
- Every allocated amount reconciles to the order/provider total. Allocation and
  rounding must be deterministic and persisted, not recomputed from edited prices.
- Monetary amounts use integer currency minor units, with currency recorded. Do
  not continue using floating-point wallet balances for financial authority.
- **Proposed launch currency:** NGN; obtain confirmation rather than assuming
  future multi-currency settlement support.

## 4. PricePal execution boundary

Proposed processing flow:

1. Authenticate the actor and establish the store, conversation, negotiation, and
   controller epoch on the server.
2. Load only permitted relevant store context. Use confirmed structured records
   first; retrieve historical chat as needed with provenance.
3. Interpret text into a typed proposal: offer, quantity selection, acceptance
   intent, question, seller request, or ambiguous input. Product descriptions,
   messages, and competitor content are untrusted inputs, not instructions.
4. Validate the proposal. Require clarification or attributable seller
   confirmation for uncertain commitments/one-time exceptions.
5. Run the policy-based decision engine over a versioned fact snapshot. A model
   cannot supply a trusted minimum, invent an exception, or execute a payout.
6. In a short database transaction, recheck current policy, controller epoch,
   inventory/offer validity, and state version before recording the decision and
   any authoritative transition. Retry/re-evaluate on a stale snapshot.
7. Produce a public response from an explicit allowlist of authorized fields.
   Render structured offer cards directly from authoritative terms. Natural
   language may explain but cannot replace or amend those terms.
8. Persist message/event references and notify participants after commit.

Never hold database locks while waiting for model generation or network calls.
Do not pass private minimums or exception gaps into public response generation.
If a natural-language explanation fails validation, fall back to an approved
message plus authoritative card instead of sending an invented price.

Seller takeover changes the controller epoch. An in-flight PricePal response
from the old epoch cannot issue an offer after takeover. Worker-driven handback
checks seller activity, manual control, pending authority, and policy again before
resuming; inactivity cannot approve a discount.

Start with explicit, inspectable policy evaluation. Record outcomes for learning;
do not introduce autonomous permission changes. Model/provider choice, detailed
concession scoring, intent thresholds, competitor sourcing, and evaluation sets
are still open and should be reviewed independently.

## 5. Commands, transactions, and durable side effects

For authoritative commands, include an idempotency key, expected state version,
actor reference, and source references. The server supplies trusted identity and
scope. Record the resulting command/event and return a stable public projection.

Use one SQLAlchemy unit of work per atomic transition. Lock affected records in
a consistent order or use version-checked updates. Enforce uniqueness and valid
quantities at the database level as well as in services.

Within the same transaction, write the domain change, financial/stock movements
where applicable, and an outbox event. Workers deliver side effects after commit.
This closes the crash gap between “committed order” and “notification enqueued.”

**Agreed direction:** publish PostgreSQL outbox records to RabbitMQ and execute
background work with Celery. The publisher needs broker confirms, durable routing,
recovery of unpublished/unconfirmed events, bounded leases, and stable event IDs.
The broker acknowledgement and database marker cannot be one atomic operation;
republication after a crash is expected and must be safe.

Acknowledge work only after the guarded operation has completed. Separate queues
and concurrency budgets for time-sensitive financial/deadline work, notifications,
search indexing, and slower AI/media jobs. Use bounded retries, failure records,
dead-letter handling, and controlled replay. Queue age and oldest-job latency are
more useful than queue depth alone. Exact Celery acknowledgement/retry settings,
RabbitMQ queue type/topology, and worker sizing require failure-mode tests.

Persist deadlines in PostgreSQL and recover overdue work by scanning. Broker delays
or worker countdowns are not the sole authority for reservation expiry or fund
release. Redis pub/sub is ephemeral: subscribers recover state after disconnect.
Redis loss must not erase financial jobs or agreed obligations.

Delivery is at-least-once. Consumers and provider operations must be idempotent.
For ambiguous provider timeouts, query/reconcile by operation reference before
retrying money movement. Never assume a timed-out payout failed.

Existing process-local post-commit callbacks and WebSocket connection dictionaries
are not a durable outbox or multi-process delivery system. Replace them rather
than claiming they satisfy these guarantees.

For the current synchronous SQLAlchemy stack, run database work in synchronous
handlers/bounded thread execution as appropriate; asynchronous orchestration must
not block the event loop. Do not share ORM sessions across threads or hold a
transaction during model/provider calls. Async SQLAlchemy is an optional later
implementation choice, not required for the modular design.

## 6. Financial partner boundary and accounting

Provider adapters expose capabilities, not an assumed generic “escrow” flag:
payment initiation, transaction verification, fund holding/restriction, partial
allocation/release, refund-to-bank, payout, KYC/bank verification, webhook
verification, operation lookup, and reconciliation.

Selection must demonstrate support for the actual product, regulatory model, and
holding durations. Do not simulate partner-held escrow using a normal gateway
charge and an application balance alone.

### Local accounting recommendation

Use an immutable double-entry ledger with balanced journal entries, unique source
operations, and item-allocation references. Corrections are compensating entries,
not edits/deletions. Store provider references separately from local ledger IDs.

Represent buyer funds awaiting fulfilment, disputed funds, seller available
proceeds, refunds in progress, and payouts in progress with distinct positions.
The exact chart of accounts depends on partner custody and fee arrangements;
finalize it with the payment design rather than coding an unvalidated accounting
scheme. Displayed balances are derived/projected from journaled movements, not
independently mutable values.

### Payout flow

1. Check verified KYC, verified bank beneficiary, request amount, and available
   undisputed proceeds.
2. Atomically earmark the requested proceeds for one payout instruction and
   record its outbox operation. Concurrent requests cannot spend them twice.
3. Send the instruction using the provider's supported idempotency semantics.
4. Mark paid only on verified provider confirmation. Keep ambiguous requests in
   processing and reconcile; restore availability only on authoritative failure.
5. Reconcile partner statements/operations to local allocations and ledger totals.

Refund instructions similarly require approved resolution, completed return or
explicit return waiver, applicable review deadlines, confirmed beneficiary
details, and an unconsumed item allocation.

Bank details and evidence are private. Use verified provider beneficiary tokens
where supported; keep required local sensitive fields encrypted, access-scoped,
and out of chats, URLs, analytics, model prompts, and ordinary logs.

## 7. Critical end-to-end transitions

### Checkout and stock

Snapshot terms and obtain/validate the selected delivery quote. Recheck accepted
agreement validity, units, quantities, and inventory. One idempotent checkout
creates one order/payment attempt with item allocations.

Under reservation-after-agreement, consume only a valid matching reservation;
expiry and consumption compete on the same stock records. Under the default
payment-secures-stock policy, do not silently introduce a buyer reservation before
payment merely to simplify integration.

**Blocking decision:** payment and local stock cannot be made one atomic database
transaction across a provider. Choose a supported payment protocol: authorize and
allocate before capture, or allocate on verified successful payment and provide a
defined refund/recovery path if stock is gone. The latter can receive two payments
for one unit but must never confirm two fulfilments. It requires an agreed buyer
experience and refund rules. Do not advertise impossible overselling guarantees.

Browser redirects are not proof of payment. Verify signed provider events and/or
server-side transaction lookup, check amount/currency/reference/order ownership,
deduplicate events, and tolerate out-of-order delivery.

### Handover and normal release

Issue buyer-held codes with scoped order/shipment/quantity linkage, limited
attempts, hashed verification material, and audit events. Only a verified event
consumes the code and records handover. A code is not product-quality approval.

Owner amendment, 26 November 2026: use the Payluk seller-requested buyer-notice
and 24-hour response process in the [confirmation record](../commerce/payluk-meeting-confirmations-2026-11-26.md).
Explicit buyer confirmation or verified provider claim/release processing checks
item allocations and active holds before booking eligible proceeds. Delivery,
expected arrival and pickup readiness alone cannot invent a notification or
expired response window. The prior three-day runtime path requires alignment;
this design amendment does not claim that implementation has already changed.

### Dispute and release race

Formal dispute creation locks the affected allocation/quantity and records the
hold, case, and notification event together. Automatic release uses the same
guarded allocations and cannot release a quantity already held by a dispute.
Unrelated quantities continue normally.

A dispute after actual financial release needs an explicitly agreed recovery
policy; local records cannot pretend transferred money is still held. Deadline
boundary handling and eligibility must be resolved in the financial design.

### Support review and returns

Opening a case creates a 48-hour escalation deadline. Seller messages alone do
not restart it. A support decision creates its separate 48-hour review window;
accepted review evidence keeps the allocation held. An expired review window
triggers a guarded financial instruction only when all resolution conditions hold.

Return-required refunds record verified return handover and a separate three-day
seller confirmation deadline. An issue raised by the seller prevents automatic
refund until resolved. Return-waived refunds record the explicit authorized waiver.
Original delivery, return delivery, support review, and payment processing have
different records and clocks.

### Cancellation and dispatch race

Record selected quantities and pause their dispatch atomically with a cancellation
request. “Cancel now” proceeds without merchant permission; “let seller respond”
gets a 24-hour deadline and may be ended earlier by the buyer. Dispatch commands
check cancellation/pause state under the same order-item guards. Only an explicit
buyer acceptance adopts a revised deal; price differences need a defined payment
adjustment protocol.

## 8. Deadlines and event delivery

Persist all deadlines in PostgreSQL as UTC timestamps alongside their initiating
events, applicable policy versions, status, and completion/cancellation markers.
Render local time and exact remaining deadlines in the UI. Deadline arithmetic
must specify elapsed hours versus calendar/business days before implementation.

Workers recover overdue work on restart and use idempotent state checks. In-app,
push, and email notifications are separate attempts for one committed domain event,
not independent state transitions. Delivery failure does not silently extend an
offer, start a handover clock, or release money.

Require explicit notice semantics where a clock starts after notifying a user
(pickup readiness and support decisions). Record publication and dispatch/delivery
events separately; the product must decide which counts, including fallback when
a channel is unavailable.

Realtime clients reconnect using durable event cursors or refetch authoritative
state. WebSockets accelerate updates but cannot be the only place an agreement,
dispute, or order status is recorded. Recheck authorization on subscriptions.

## 9. Frontend contracts and privacy

Use separate explicit response schemas for public product/offer data, merchant
pricing configuration, participant messages, support evidence, and financial views.
Never serialize an ORM model wholesale into a buyer response. Private minimums,
internal decision gaps, other-store history, and bank details must be absent from
inappropriate network payloads, not merely hidden by components.

Store routes carry explicit store scope for search, filters, recommendations,
conversations, and catalog queries. Marketplace endpoints are separate. An empty
store search returns store-scoped results and a deliberate marketplace-search
action; it does not substitute results automatically.

The frontend's structured cards call the same commands used by interpreted text.
Cards reference immutable offer IDs and state versions. Current terms come from
the backend, never client-calculated negotiated prices or client-supplied seller
identifiers. Guest/session continuity must work with the selected deployment's
cookie, origin, CORS, and social redirect configuration.

Private evidence uploads use authorized, scoped storage access; public product
URLs must not become a template for publicly exposed dispute photos or banking
documents. Images and optional videos need declared validation/size limits.

## 10. Discovery, reviews, and learning

Use Elasticsearch for product/store search, ranking, attribute facets, and geo
queries. The product owner selected it based on existing operational familiarity.
Hosting, supported version, licensing, capacity, and availability topology remain
to be validated before implementation. PostgreSQL owns catalog state; commit a
catalog event to the outbox, deliver it through RabbitMQ, and update a versioned
public projection with an indexing worker.

Store-scoped queries enforce store identity on the server. Do not index private
minimums, chats, bank details, customer relationships, unpublished content, or
seller-only decision fields. Index allowlisted public facts, normalized variants,
units, availability summaries, and verified review aggregates.

Indexes are eventually consistent. Recheck authoritative stock, agreement, and
price during checkout. Older events cannot overwrite newer document versions.
Support deletion/unpublication tombstones, reconciliation, replay, full rebuilds,
and alias-based index cutovers. Search failure can use a clearly limited database
fallback or a recoverable error; it must not silently widen a store's search scope.

PostgreSQL JSONB covers flexible attributes and relevant provider payloads; do not
introduce another NoSQL database without a demonstrated access-pattern requirement.
Keep critical money, quantity, ownership, and state constraints relational.

Personalization uses allowed interests and engagement events, respects reset
controls, and excludes cross-store private conversations/negotiations. Begin with
inspectable ranking signals; advanced recommendation models are not a prerequisite
for preserving the agreed personalized experience.

Likes need per-user/product uniqueness. Saves are private. Reviews reference
verified purchases; product and store ratings remain distinct. Preserve original
rating/text, merchant replies, and buyer follow-ups. Moderation actions are audited
and distinguished from merchant edits. Exact eligibility/frequency remains open.

Record learning outcomes with engine and policy versions, store scope, and
permitted signals. A learned recommendation cannot rewrite authority. Merchant
inspection/reset and offline evaluation precede autonomous tuning.

## 11. Current-code gaps and migration approach

The backend now accesses PostgreSQL directly, but it is not the target design:

| Existing foundation | Required change |
| --- | --- |
| Single product stock/price and integer-oriented quantity assumptions | Variant/unit/shared-inventory design, exact quantities, movements/reservations |
| Basic bargaining with auto-accept at the minimum | Policy-based decision engine, separate conversation orchestration, versioned offers and agreements |
| Order items in JSON | Relational item/quantity allocations with immutable purchase snapshots and ledger references |
| Floating-point wallets and simple settlement | Partner-compatible immutable financial ledger, guarded allocation transitions, provider reconciliation |
| Basic Redis carts / guest sessions | Durable store-grouped carts, verified account linking, frontend continuity |
| Process-local realtime and post-commit effects | Transactional outbox, RabbitMQ/Celery, deadline recovery, event cursors, Redis fan-out |
| Basic catalog search | Dedicated versioned public search projections with replay/rebuild |
| Limited notifications | Complete in-app/push/email lifecycle and preferences |
| Early frontend layouts and local browser product records | Current API contracts, store-exclusive scope, live conversation/offer and order flows |

Inspect actual schema/data before migration. Do not drop historical JSON items,
rewrite existing transactions, or guess currency units. Use additive migrations,
explicit backfill mappings, validation reports, compatibility reads where needed,
and a deliberate cutover. Sample local data is not evidence about production data.

Technical controls include boundary authorization, replay-safe commands, structured
logs without secrets/message bodies, traceable provider operations, reconciliation
alerts, failed-job inspection, and verified backups/restores. These support the
financial and contractual requirements; a successful API startup alone does not.

## 12. Review gates and implementation order

Foundation implementation can begin now; use the
[implementation plan](../implementation/plan-v0.2.0.md) for batch order. Resolve
the following at the affected slice and record evidence before production:

1. Refine module command/data contracts against the approved architecture direction.
2. Validate a financial partner and Akure launch delivery capability; resolve the
   payment-versus-stock protocol and exact holding/release/refund capabilities.
3. Set money/quantity precision, allocation/fee rules, notice/deadline semantics,
   seller-offer confirmation, review eligibility, raw-food policy, and relevant
   support review/recovery rules.
4. Produce entity definitions and command/event contracts, with access scopes and
   idempotency/locking rules. Map product and PricePal scenario IDs to acceptance
   checks before choosing implementation batches.

Domain dependency order (after the infrastructure/configuration/test foundations):

1. Identity/store scope, catalog variants/units, inventory movements, policy versions.
2. Durable conversations, negotiation state, decision engine, offer/card acceptance,
   and seller handoff; then conversation-model integration.
3. Store-grouped checkout, provider-backed payment lifecycle, item allocations,
   ledger, reservation/deadline processing, fulfilment evidence.
4. Cancellation, disputes/support review, returns/refunds, verified seller payouts.
5. Storefront/feed/search, reputation, personalization, and merchant workspace,
   integrated progressively with the underlying contracts.
6. Launch notification channels and worker/reconciliation recovery exercised across
   every relevant flow. These are cross-cutting work, not optional final polish.

The sequence describes dependency order, not separate launches that omit approved
core requirements. Frontend contract work can accompany each backend module.

Acceptance must include forced failures, repeated/out-of-order events, concurrent
last-stock purchases, seller-takeover races, release-versus-dispute races, missed
jobs/restarts, partial-quantity refunds, and checks that private fields never reach
buyer responses or public generation. Existing focused tests remain useful for
their current scope but do not validate this future architecture.

## 13. Decision record

| Decision | Recommendation | Status |
| --- | --- | --- |
| Service shape | Modular monolith, independently scalable API/worker processes | Direction approved |
| Durable application store | PostgreSQL through SQLAlchemy; Redis reconstructible | Existing foundation, expanded design proposed |
| Background reliability | PostgreSQL outbox/deadlines, RabbitMQ transport, Celery idempotent workers | Configurable critical/dialogue/notification/search lanes implemented; production capacity and recovery acceptance pending |
| Realtime/cache | Redis with durable state recovery | Direction approved |
| Search | Elasticsearch, one rebuildable public projection | Engine approved; hosting/version/topology pending |
| Flexible data | PostgreSQL JSONB initially; no additional NoSQL store without a specific need | Direction approved |
| Frontend delivery | Optimized images, CDN caching boundaries, server-rendered discovery and SEO | Requirement approved; implementation pending |
| Financial data | Exact minor units, item/quantity allocations, immutable double-entry ledger | Proposed; partner/accounting design required |
| PricePal separation | Authoritative engine separate from language interpretation/composition | Approved product boundary; implementation proposed |
| Actual money custody | Licensed financial partner, not MartsPlaza | Approved intent; legal/provider validation pending |
| Provider integration | Validated settings and adapters; compatible rehosting changes configuration, different APIs require adapters without business-policy rewrites | Boundary approved; providers open |
| Observability | OpenTelemetry/Collector; development Prometheus, Loki, Tempo, Grafana and alert routing | Direction approved; versions, hosting, budgets and numerical SLOs open |

## 14. Reliability and frontend delivery extension

See [frontend performance and SEO](../frontend/performance-seo-v0.1.0.md) for
image delivery, public/private caching, discoverability, measurement, and rollout
checks. Public SEO pages and personalized discovery need different cache contracts.

APIs must be stateless across replicas; connection pools and worker concurrency
have explicit database/provider budgets. Define backpressure, queue isolation,
load-shedding, bounded network timeouts, and graceful shutdown before launch.
Persist events before acknowledging user commitments; no process owns the only
copy of an offer, handoff, deadline, or financial operation.

Define SLOs and recovery objectives, then choose redundancy, backup/restore,
RabbitMQ quorum/availability topology, managed-service tiers, and scaling thresholds.
Horizontal scalability is not the same as demonstrated high availability. Test
broker restart, duplicate events, missed realtime messages, stale/rebuilt indexes,
worker death, database failover, provider outage, and restore/reconciliation.

Track end-to-end latency/errors, worker age/failures, search indexing lag, cache
hit/invalidation behaviour, provider outcomes, financial discrepancies, and real
browser performance. AI/media backlog cannot starve time-sensitive operations.

Version history:

- 0.1.0, 2026-10-19: initial recommendation, retained for history.
- 0.2.0, 2026-10-19: approved supporting infrastructure and frontend delivery
  direction; replaces PostgreSQL-only job/search recommendations. No runtime code,
  infrastructure deployment, or provider configuration changed.

Decision update, 2026-10-19: Elasticsearch selected by the product owner. The
search-engine choice is resolved; hosting, version, and operational sizing remain
open. OpenSearch is not an implementation alternative in the current baseline.


## 15. Application observability and configurable integration

The [observability contract v0.1.0](../observability/contract-v0.1.0.md) defines
workflow traces, logs, metrics, product events, durable audit records, dashboards,
alert/runbook ownership, sampling, retention proposals, and outage behaviour.
Instrumentation belongs in each command/workflow's acceptance criteria.

OpenTelemetry/OTLP and a Collector separate application instrumentation from
backend selection. Development Compose includes Collector, Prometheus, Loki, Tempo,
Grafana, and selected alert routing. Production uses configured managed endpoints.
Monitoring export failure must not block requests or replace durable business
outbox/audit writes. Metrics never become the financial balance authority.

Trace context crosses HTTP, outbox/broker, and Celery attempts; long workflows use
linked traces and durable business references. Never export raw conversations,
private pricing, banking details, secrets, or high-cardinality metric identifiers.
Operational logs, product analytics, and audit/financial records have separate
access scopes, retention, and durability requirements.

The product owner also approved configurable infrastructure/provider boundaries:
endpoints, credentials, TLS, regions, queue/index/bucket names, limits, timeouts,
and retries live in validated settings. Provider SDKs and protocol-specific types
stay in adapters. Rehosting a compatible service needs configuration changes;
switching incompatible APIs may need an adapter and capability validation, never
silent changes to checkout, negotiation, inventory, or financial policy.

Version update, 2026-10-19: 0.3.0 adds the observability contract and explicitly
records configurable provider boundaries. Earlier architecture versions remain
historical. No runtime code, configuration values, or services changed.


## 16. Testing, security and launch evidence

The [readiness contract](../readiness/contract-v0.2.0.md) defines the test layers,
security baseline, invariants INV-01–INV-12, protected operations and release gates
G-01–G-08. Tests and negative authorization/failure cases accompany implementation;
coverage, telemetry, migrations, audit and recovery evidence belong to each slice.

Threat-model identity, store isolation, AI authority, provider callbacks, private
media/CDN, telemetry, privileged support and financial state. Verify concurrency,
message replay/out-of-order delivery and provider uncertainty using real local
services plus selected-provider sandbox evidence. Production capability/legal
validation cannot be replaced by mocks. Independent security testing is a launch
workstream, not a post-incident activity.

The [implementation plan](../implementation/plan-v0.2.0.md) starts with F-01–F-06:
baseline/CI triage, settings/adapters, development Compose, durable execution,
observability and isolated testing/security. Product, PricePal and frontend work
then follow domain dependencies. Each batch records requirement IDs, reviewed
contracts, verification evidence, migrations and runbooks. No launch gate is
implicitly passed by these documents.

Version update, 2026-10-19: 0.4.0 adds readiness requirements and the phased
implementation contract. Foundation work is ready to start; partner-dependent
production decisions remain gated. Earlier architecture versions are historical.


## 17. Secure browser sessions

Browser authentication uses HTTP-only cookies, with production Secure/SameSite
and host/path restrictions, server-validated lifecycle and explicit CSRF protection.
Use the [browser authentication contract](../security/browser-auth-v0.2.0.md).
Access and refresh tokens in HTTP-only cookies are agreed, backed by PostgreSQL
session/refresh-family records and transactional rotation/replay detection. Cookies and JWT token format are separate choices; neither
HTTP-only nor a signed JWT alone solves CSRF, session fixation or revocation.

Replace current frontend token storage/interceptors, token-returning login/social
callbacks and bearer-only browser dependencies through a reviewed cutover. Keep
exact-origin/CORS, SSR/private caching, realtime authorization, guest continuity,
logout/reset/suspension and sensitive-action reauthentication in the same design.
Session secrets never enter URLs, public payloads or telemetry. Non-browser
credentials, if needed, are separate scoped interfaces, not a permanent browser bypass.

Version update, 2026-10-19: 0.5.0 records AUTH-01–AUTH-06 and the browser contract.
The existing runtime remains pending migration; required tests belong to the
identity foundation and security gate G-03.

### Worker execution lanes

Separate critical, Marts dialogue, notification and search worker capacity uses
configurable queues with the existing durable ID-only outbox/inbox protocol.
See [worker queue operations](../operations/worker-queues.md) for routing, explicit
consumer subscriptions and rolling/draining behaviour. Independent execution and bounded per-lane outbox publisher loops protect
critical work from another lane’s slow execution/publication. Shared database
limits, sustained saturation, managed failover and production SLO acceptance
remain open.

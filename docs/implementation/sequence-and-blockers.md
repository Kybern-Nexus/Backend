# Implementation sequence and explicit deferrals

2 December 2026: Shipbubble scheduled cancellation/replay has actual sandbox
acceptance (E-T02-017); fee returns, usable waybills/physical delivery, signed
callbacks and rider/recipient proof remain open while provider clarification is
awaited. Independent R-04 engineering work now includes an isolated local restore
rehearsal (E-R04-001) with complete data/logical-schema comparison, retained work
receipts/deadlines and uncertain courier submission fences. The proposed recovery
targets are 15-minute RPO / one-hour RTO. Full R-04/G-06 still depends on R-01,
DEC-07 owners/targets validation, actual backup/PITR, realistic volume, external
reconciliation and deployed incident/release evidence. Nothing is silently skipped.


26 November owner update: [Payluk meeting confirmations](../commerce/payluk-meeting-confirmations-2026-11-26.md)
resolve the recorded capability questions and approve the seller-requested
24-hour buyer-notice process and retained collected commission. Small wallet
transfers, item disputes, refund destination and failed-payout fee reversals are
confirmed; local waiver/funding/idempotency work is our responsibility. The
newly introduced separate-wallet question is not a new provider gate. The
tracker separates this unblocked implementation from executed acceptance.

Current guidance reconciled 25 November 2026. Read the
[generated status](status.md) and [incoming-review register](upstream-review-status.md)
for current next actions. The dated rollout notes below preserve earlier scope,
decisions and validation; an old “next” statement is not today's work queue.

Foundations/domain/Marts/feed retain their scoped verified evidence. Other
implemented modules retain their external acceptance gates. Payluk release and
payout adapters exist; exact commission routing, partial-release/refund contracts,
unsupported multi-line/store-credit checkout and fresh full provider acceptance
remain explicit. Shipbubble packing/order booking is implemented; unsigned
simulator callbacks remain unresolved. Merchant delivery is deferred; MartsPlaza
delivery uses configured nationwide eligibility and store pickup obeys listed hours.
The supported Payluk checkout accepts one line and a known quoted delivery fee;
it does not yet accept pooled multi-line or store-credit payment.

Current commercial/verification authority is the linked launch policy and
bank-only merchant policy, not superseded 3%/blanket-KYC/Akure-only notes.
Production governance, actual provider/device/model acceptance and independent
release/restore work remain in R-01–R-05. See the review register for issue 7's
hosted acceptance and separate session/logo regressions.

## Historical rollout notes — began 26 October 2026

The tracker is a dependency graph, not permission to silently bypass unfinished
work. Before changing modules, record what is complete, what is deferred, why,
and which dependency/decision closes it. A partially implemented screen is not
verification of its full module. Engineering choices should be proposed and
resolved by engineering; missing production credentials alone do not block all
provider-independent implementation.

## Current checkout position

C-01 local implementation is committed and pushed. C-02 local implementation now
includes public optional reservations, payment/stock coordination and recovery;
see [completion evidence](evidence/c-02-local-completion.md). Only the explicitly
deferred live provider adapter and provider acceptance remain. The tracker uses
`implemented`, not `verified`, while those external acceptance facts are absent.

Launch commercial policy is amended on 18 November 2026: 5% on the agreed pre-promotion merchandise
price, excluding delivery, with the eligible one-time 30-day waitlist waiver.
Proportional discounts, delivery allocation, partial refunds and commission
reversals follow the amended voluntary-versus-protected refund rules in the current launch commercial policy. Real provider charges, tax facts and
custody/refund capabilities still require provider confirmation; unknown is not
zero. Further clarifications below are chronological history, not open policy.

T-01 local ledger/allocation, separated proceeds and reconciliation core are now
implemented; see [T-01 evidence](evidence/t-01-local-ledger.md). Live provider
acceptance remains deferred. Next independent implementation is T-02 verified
fulfilment, with financial release/payout authority remaining gated. No module is
silently skipped and no local synthetic funding proof authorizes launch.

## Deferred tasks and independent work

| Task | Why full completion waits | What can be built beforehand |
| --- | --- | --- |
| C-02 | Live DEC-01/DEC-12 provider capabilities and signed sandbox evidence are user-deferred | Local policy, holds, consumption, expiry, uncertainty and recovery implemented; initiation/callback adapter remains disabled. |
| T-01 | Signed provider operations/statements, fees/taxes and custody/reversal acceptance are user-deferred | Local balanced journals, exact item allocations, separated proceeds and reconciliation implemented; live settlement remains gated. |
| T-02 | C-01; provider coverage and verified handover/return semantics | Merchant fulfilment and handover contracts; no claim of nationwide platform serviceability. |
| T-03 | T-01/T-02; custody and release/deadline rules | State/event contracts; real payout activation needs provider capability and reconciliation evidence. |
| T-04 | T-01/T-02; dispute authority/deadline rules | Case/evidence contracts and item-level hold design; money changes require authoritative allocations. |
| T-05 | T-04/T-03; refund/return/fee rules | Return evidence and refund-state contracts; actual bank refunds require confirmed provider behavior. |
| E-02 | T-02/T-04 purchase facts; E-04 privileged moderation activation | Provider-independent engagement/review/photo implementation passed E-E02-002. Real staff authorization/runbooks remain an explicit E-04 dependency. |
| E-03 | T-03/T-04/T-05 for complete merchant operations | Existing catalog, stock and availability screens are partial coverage; payouts/proceeds cannot be fabricated. |
| E-04 | T-04/T-05 and human-support authority | Accessible workspace shell/contracts; case decisions need real rules, permissions and audit. |
| E-05 | DEC-10 notification delivery/consent choices; technical prerequisites complete | In-app delivery, subscriptions/preferences, event contracts and local email/push adapters. This is an engineering decision to resolve, not a financial-provider dependency. |
| E-06 | E-02/C-02 and hosting/cache budgets | Optimize each implemented screen now; reserve whole-product performance/SEO acceptance for the complete scope. |
| E-07 | Complete owning workflows and notification/performance modules | Add instrumentation with each feature; do not claim final operational coverage yet. |
| R-01–R-05 | Complete product flows and agreed operational owners/targets | Run feature tests/security checks now; final release, load, assessment and recovery acceptance needs the actual release candidate. |

Full closure evidence for C-01 remains in
[evidence/c-01-completion-boundaries.md](evidence/c-01-completion-boundaries.md).
This document does not resolve decisions, change accepted product requirements,
or mark partial tasks complete.

## Product-owner clarification, 2026-10-26

Platform-arranged delivery launches within Akure, replacing the previous nationwide
launch requirement. Merchant-arranged coverage remains merchant-configurable;
nationwide browsing is unchanged. Financial and delivery providers are not yet
selected. Provider research is required; no provider capability is assumed. DEC-12
was not understood or approved; explain launch fees and partial-refund examples
one at a time rather than adopting the proposed allocation policy.

Seller-fault delivery refund clarification: the product owner approved refunding
the affected item’s merchandise-value-proportional share of original delivery.
Merchant-approved change-of-mind returns retain the original delivery charge.
Return-shipping costs and commission/provider-fee reversals are separate decisions.

Further approved commercial rules: reverse platform commission on refunded
merchandise; sellers bear provider charges on successful sales and non-refundable
charges on seller-fault refunds without buyer deductions. Return shipping is
seller-paid for seller fault and buyer-paid for approved change of mind, unless
an alternative is explicitly agreed. Partial-quantity/discount basis and precise
promotion eligibility/timing are the next clarification batch.

Latest clarification: proportional partial-quantity refunds use actual paid
amounts. Waitlist verified-email eligibility, first opening-for-orders activation
with a published product, one-time 30-day clock and payment-confirmation fee lock
are approved. Promotional discounts do not reduce commission; PricePal negotiated
price versus original listing price and discounted-item reversal arithmetic are
being clarified explicitly before financial authority is wired.

Commission clarification resolved: use the agreed negotiated price before
promotion (or listed sale price absent negotiation), and reverse proportionally
on refunded quantities, fully on full refunds. Remaining discount questions are
store-wide proportional allocation and fee-shortfall handling. Provider/tax facts
remain external confirmations, not unanswered original-price policy questions.

The owner approved proportional store-wide merchant discounts over eligible
agreed pre-promotion amounts and rejection of promotions with commission/provider
fee shortfalls. The commercial questions raised in these clarification batches
are now answered. Outstanding provider/tax/custody facts and workflow execution
are tracked separately, not described as unanswered discount-policy questions.

## T-02 provider-independent implementation

T-01 was pushed at Backend `89a496c`. T-02 now implements atomic paid scope,
merchant packing/dispatch queue and UI, durable pickup readiness/explicit notice
acknowledgment and collection clock, buyer-approved deadline decisions, overdue
cancellation/refund requests, private code budgets and exact paid-item physical
handover proof. Original promises remain immutable; no activity releases funds.
See [evidence](evidence/t-02-fulfilment-foundation.md).

T-02 is implemented locally, not launch-verified: DEC-03 GIGL real serviceability,
quotes, booking and carrier evidence remain user-deferred; E-05 owns external
push/email delivery evidence, background reminders and unacknowledged-readiness
escalation; T-05 executes/reconciles cancellation refunds and eligible stock
restoration. T-03/T-04 apply confirmation/dispute/release authority to handover
proof. These are explicit acceptance boundaries, not silently skipped local work.
The next independent module is T-03; live financial authority remains gated.

## T-03 first receipt/review slice

T-02 is pushed as Backend `d838b46` / Frontend `7ae4996`. T-03 is now in progress:
item/quantity receipt acknowledgments and durable three-day review scheduling
are implemented locally. The review is deliberately blocked while dispute and
custody authority are unavailable; no local acknowledgment releases proceeds.
Trusted KYC/bank facts, payout reservations, provider-neutral request/lookup and
reversal/reconciliation are still local T-03 work, not only provider deferrals.
See [receipt contracts](../commerce/receipt-confirmation.md).

T-03 payout follow-up now implements trusted current KYC/bank bindings, exact
multi-item reservations, one-call submission fences, lookup-only timeout recovery,
canonical outcomes, fee-aware return accounting and reconciliation quarantine.
See [payout contracts](../commerce/payout-orchestration.md) and E-T03-002. Actual
item release authority, production dispatch wiring, complete statement matching
and controlled conflict resolution remain local work; signed provider integration
and sandbox acceptance remain externally deferred. Public withdrawals stay off.

T-03 dispatch/release follow-up now wires durable payout outbox/worker execution,
watchdog leases, bounded lookup recovery and no-adapter waiting/resume. Guarded
internal item release binds current per-item coverage to exact provider approval,
with cumulative quantity/rounding and causal receipt/deadline checks (E-T03-003).
Actual T-04 coverage, release-request orchestration, external statement mapping,
controlled support resolution and commission-release authority remain incomplete.
No live source/adapter/public payout activation is implied.

## T-03 local completion follow-up (2026-10-28)

The historical unfinished lists above describe earlier slices. Release-request
orchestration, controlled non-financial review and local observation-window
matching are now implemented (E-T03-004). This follow-up completes merchant
proceeds/history UI, partial receipt UI, bounded/minimal payout reservation
locking, durable reminder intents and workflow/backlog observability.
See [the completion matrix](../commerce/t03-provider-independent-completion.md).
Only provider/module acceptance boundaries may remain; no historical local gap
should be relabeled as an external provider dependency.


## T-04 first cancellation slice (2026-10-28)

T-03 and development integration are pushed as Backend `d12d7b6` / Frontend
`a842c8f`. T-04 is now in progress. Exact paid-item cancellation, cancel-now/wait
24 hours, durable expiry and buyer early cancellation are implemented locally.
The whole-order shipment is conservatively paused; money and stock do not move.
See [the scope and remaining work](../commerce/item-cancellation.md). Revised
deals, formal disputes/evidence, escalation, human decisions and release coverage
remain local work, not provider deferrals. All T-04 acceptance criteria remain
pending until those complete.

## T-04 revised prices and formal disputes follow-up (2026-10-28)

Price-only revised-deal proposal/explicit acceptance and formal item cases are
implemented locally. Cases have encrypted participant discussion, conversation
links, exact financial holds or truthful shortfall review, immediate support
requests and original 48-hour escalation. Accepted price targets do not execute
refunds. The existing never-funded checkout cleanup module is preserved separately.
See [revised deals](../commerce/revised-deals.md) and
[item disputes](../commerce/item-disputes.md). Private attachments, mutual
resolutions, human decision/review clocks, complete release coverage and
affected-line fulfilment remain local gaps. T-04 stays in progress.

## T-04 private photo evidence follow-up (2026-10-29)

Buyer and merchant can attach bounded, metadata-free JPEG/PNG/WebP evidence to
a formal case. Sanitized WebP content and its immutable audit reference are
encrypted and committed transactionally in the configured PostgreSQL database.
Participant-only downloads never use the public catalog bucket or CDN.
The UI supports exact-byte command retry and private authenticated download.
See [the evidence contract](../commerce/item-disputes.md#private-photo-evidence).
Documents/video remain unsupported. Mutual resolutions, staff decisions/review
windows, complete release coverage and affected-line fulfilment remain local
T-04 work, separate from user-deferred provider activation.

## T-04 explicit mutual resolution (2026-10-29)

Versioned, immutable case outcome proposals and counterpart acceptance are
implemented with stale-activity checks, same-command replay and no financial
execution. Agreed cases retain their holds and do not auto-escalate as unresolved.
Backend integration passes (955 passed, 5 broker-only skipped), focused checks
pass (61) and the disposable migration round-trip passes. TypeScript/ESLint pass.
The production worker build execution was canceled; sandbox fallback cannot read
the child TypeScript configuration. Browser validation of this new UI is pending,
not skipped or claimed complete. Finish that validation before acceptance.
Human decisions/review windows, release coverage and item-scoped fulfilment remain
local T-04 work; provider activation remains separately deferred.

## T-04 resolution UI validation completed (2026-10-29)

The E-T04-004 execution blocker is cleared. Production webpack build passes with
TypeScript and 36 routes; five real-API Chromium journeys pass in 2.1 minutes.
The resolution flow verifies merchant proposal, new-activity stale protection,
replacement proposal, explicit counterparty acceptance, identical lost-response
retry, pending labels on both sides and unchanged balances/scope/deadline.
Source hashes match the previously validated backend revision (955 passed,
5 broker-only skipped). See E-T04-005. T-04 remains in progress: human decisions
and the 48-hour review/new-evidence hold, complete release coverage and affected-line
fulfilment remain local work. Provider activation remains separately deferred.

## T-04 provider-independent completion (2026-10-29)

The earlier outstanding local T-04 slices are now implemented: guarded human
per-item decisions, original review clocks and explicit new-context assessments;
authoritative local release coverage; conserved partial proceeds; and immutable
remaining-quantity packing/handover scopes. Financial holds never silently alter
parcel contents. A packing change invalidates its previous handover code, and an
uncertain review request retains its original command across a newer decision.

See [the completion matrix](../commerce/t04-provider-independent-completion.md)
for every requirement and its acceptance boundary. T-04 is implemented rather than
launch-verified: E-04 supplies real staff authorization/workspace; T-05 supplies
verified returns, refunds, settlement and eligible stock restoration; E-05 supplies
external notification delivery. Custody/carrier activation remains user-deferred.
Post-dispatch ordinary cancellation and multiple shipment/handover policy remain
explicitly open; documents/videos are unsupported. No local support role, provider
success, refund or release is fabricated. T-05's independent lifecycle is next.

E-T04-006 records the final evidence: 983 backend/broker checks passed in the full
run; the two disk-watermark search failures passed on exact rerun after deleting
regenerable build output. Five real-API browser journeys pass (2.8m), production
build passes (36 routes), migration round-trip and static/tracker checks pass.
No single clean 985-test run or live provider/staff acceptance is claimed.

## T-05 started: outcome and return/refund readiness (2026-10-29)

T-04 was committed/pushed as Backend `19939c3` and Frontend `42a314c` before this
slice. The first T-05 view consumes authorized case details and displays exact
item quantities, accepted outcomes and remaining review prerequisites. Proposals,
open review clocks, pending/accepted reviews, fresh support requests and financial
shortfalls cannot become return/refund authority. No return clock or bank form is
fabricated. See [the contract and remaining local work](../commerce/return-refund-readiness.md).
T-05 remains in progress; return instructions, verified receipt/three-day handling,
policy snapshots, bank verification, refund intents/reconciliation and stock
settlement are still implementation work. Provider activation stays deferred.

## T-05 agreed returns and receipt conditions (2026-10-29)

The subsequent local refund/policy coordination work is now described in
`docs/commerce/refund-coordination.md`. It adds frozen merchant policy versions,
private buyer bank-name confirmation, funded exact refund plans, durable
single-submit/recovery fences, verified settlement and stock assessment. Local
shipment-scope fencing, reconciliation controls and new UI journey acceptance
remain explicit implementation work, separate from provider onboarding. The
task stays in progress; no live transfer adapter is enabled.

Participant-reviewed seller-paid return arrangements, immutable encrypted scope,
recipient receipt/problem checks, a default-denied internal carrier-proof seam and
original three-day due handling are implemented. Physical receipt can be retained
while outcome review still blocks refunds. A later human decision with the same
return scope reuses the accepted arrangement and receipt, never a second parcel.
See [the return contract](../commerce/return-arrangements.md).
T-05 financial instruction/settlement, bank verification, policy snapshots and
changed-scope/problem resolution remain implementation work; carrier onboarding
and E-04/E-05 activation retain their separate acceptance boundaries. An elapsed
return window means a satisfied return condition, not completed refund payment.

## T-05 provider-independent completion (2026-10-30)

T-05 is implemented. E-T05-004 supersedes the earlier local gap lists: refund/handover fencing, reviewed reconciliation, completed-order classification, deadline cancellation repair and active bank/stock browser acceptance passed. The full suite passed 1,045 tests and all five final browser journeys passed. Only real partner contracts/onboarding, authenticated staff authority and external notification acceptance remain pending; live financial integrations remain disabled. See [completion contract](../commerce/t05-provider-independent-completion.md).

## E-02 provider-independent completion (2026-10-30)

E-02 is implemented with E-E02-002 evidence: public counts, private saves, verified product/store reviews, immutable follow-ups, photo publication/retries, reporting and audited hide/restore all work locally. The owner confirmed that verified handover unlocks reviews even during disputes, and approved the moderation grounds. Actual privileged staff activation is explicitly linked to E-04; it is not an unexplained skipped item. No independent E-02 code remains unfinished. The next implementation task in the sequence is E-03.

## E-03 provider-independent completion (2026-11-04)

E-03 is implemented with E-E03-001: whole-store catalog/reporting/queues, canonical deadline attention, named seller reviews, Marts activity, presence and accounting-backed proceeds/payout navigation passed focused API, telemetry, production-build and five real-API browser journeys. No independent E-03 code remains outstanding. The task remains implemented rather than verified because financial/provider prerequisites retain their existing activation gates. Next in sequence is E-04 human support, including explicit staff authority and DEC-07; these cannot be inferred from merchant identity.

## E-04 provider-independent completion (2026-11-05)

E-04 is implemented with E-E04-003. Invited session-MFA staff, assigned case decisions/reviews/return revisions, immutable retry receipts, review moderation, nonfinancial reconciliation, operator administration and synthetic runbooks are complete. The full backend/broker suite, production build, migration round-trip and complete ordered browser suite passed. Earlier local unfinished lists are superseded by the [completion evidence](evidence/e-04-completion.md). Actual DEC-07 operations/security signoffs and live provider/notification acceptance remain explicit production gates. Next in sequence is E-05.

## E-05 notification foundation (2026-11-07)

E-05 is implemented: owned inbox/preferences, Web Push subscription lifecycle,
configurable SMTP and Web Push delivery, trusted transactional sources, receipt
reminders, durable recovery fences and audited operator recovery are complete
locally. DEC-10 still requires production sender/domain and real-device push
acceptance. Remaining workflow event families and deployed dashboards/alerts are
E-07 work. See [E-05 evidence](evidence/e-05-foundation-2026-11-07.md).

## E-06 application completion (2026-11-07)

E-06's application scope is implemented: public product/store metadata and safe
structured data, bounded sitemaps, responsive managed media, cache boundaries,
bounded feed retention, font/loading improvements and repeatable real-API
performance/accessibility acceptance. See [the contract and production
handoff](web-performance-seo.md). Local evidence does not establish CDN cache
HIT/purge behaviour, real-user mobile percentiles or partner-backed checkout.
DEC-11 and release acceptance retain those explicit checks. E-06 is implemented,
not production verified. The next application task is E-07's remaining workflow
notifications, observability and runbooks.

## E-07 application completion (2026-11-07)

E-07 is implemented with E-E07-003: remaining workflow/deadline notifications,
canonical financial-outcome safeguards, scoped support updates, bounded
notification diagnostics, provisioned dashboard, actual local alerts, audited
recovery and Collector-outage acceptance passed. Full backend verification passed
1,202 tests; separate broker, financial-negative and real-API browser checks also
passed. See [completion evidence](evidence/e-07-completion-2026-11-07.md).
No independent E-07 application work remains. Production receiver/escalation,
DEC-07 owners/SLO/security signoff, production SMTP/device acceptance, web/CDN
and partner gates remain explicit. Continue in order with R-01 release-candidate
browser/integration and invariant acceptance, keeping unavailable external
acceptance pending rather than silently skipping it.

## R-01 first candidate review (2026-11-08)

R-01 is in progress. E-R01-001 records 1,214 passing backend/broker tests, 33
initial ordered browser journeys, and final affected-page/notification/SEO
regressions after repairing a 320px conversation loading shift. Supporting-service
log bounds and the six-GiB Compose envelope are repaired. The
[62-row coverage map](../readiness/r01-coverage.md) validates executable
references without treating mapping as a passed scenario.

BUY-01/BUY-02/MP-01 guest negotiation and conversation/offer carry-over are not
implemented; guest-cart continuity alone is insufficient. D-01's corresponding
criterion and dependent verified statuses are corrected while existing feature
evidence remains recorded. See [findings](../readiness/r01-findings.md).
Implement the secure guest lifecycle next, and retain the
[partner/manual acceptance plan](../readiness/partner-acceptance-plan.md) for the
accounts being prepared by the owner. R-01 is not complete and later release
gates are not silently passed.

## R-02 local reliability boundaries (2026-11-12)

Local evidence now includes dependency/restart recovery, lane-isolated workers
and publishers, aggregate queue observability, large-backlog query indexes,
controlled notification backlog/drain with critical progress, and configurable
per-process PostgreSQL pool boundaries. These checks are incremental evidence,
not a completed production capacity assessment. See the R-02 evidence records
and [database connection budget](../operations/database-capacity.md).

R-02 remains in progress. Agreed workloads/SLOs, representative deployed resource
and connection limits, actual broker saturation, managed-service failover,
provider/CDN/device acceptance and independent operational ownership remain open.
R-01 and DEC-07 dependencies are unchanged. R-03 security assessment and R-04
restore/incident rehearsals retain their own acceptance criteria; local R-02
checks do not satisfy those gates automatically.

## R-03 engineering assessment started (2026-11-12)

R-02's remaining deployed workload/SLO and external acceptance gates stay open.
The independent R-03 engineering slice now audits exact dependency locks, applies
available targeted Python/JavaScript fixes, restricts image formats before
parsing, and gates both repository builds on dependency scans. See the
[engineering security register](../security/r-03-engineering-baseline-2026-11-12.md)
for findings, scope and the development-tool advisory backlog resolved by E-R03-002. Independent
assessment, candidate-wide privacy/authorization review, secret/image checks and
production security/operations authority remain separate launch work.

## R-03 catalog boundary slice (2026-11-12)

E-R03-003 fixes the pre-ownership private resource existence signal and adds
signed-session acceptance for public catalog/store/SEO, private merchant reads,
CSRF-valid foreign writes and untrusted search-source rehydration. Full backend,
focused privacy and real-API merchant inventory checks passed. See the
[catalog security assessment](../security/r-03-catalog-boundaries-2026-11-12.md).
Other domain/privacy boundaries and independent security acceptance stay open;
this does not complete R-03 or change deployed/provider/operations gates.

## R-03 conversation/Marts context slice (2026-11-12)

E-R03-004 fixes inconsistent private child-record denials and verifies account
session access, same-buyer cross-store separation, prepared Marts context and
nonparticipant command rejection. Full backend/broker and ordered merchant/
conversation browser checks pass. See the
[conversation security assessment](../security/r-03-conversation-boundaries-2026-11-12.md).
Financial/support, telemetry/export, SSR/cache and infrastructure/independent
security acceptance remain separate work; R-03 is still in progress.

## R-03 refund-bank/support slice (2026-11-12)

E-R03-005 aligns support-case denial messages and verifies buyer-only masked
bank views, unrelated-account rejection, actual staff MFA/assignment and private
response handling. Full backend/broker, focused financial/payout/support and
real-API support browser checks pass. See the
[financial privacy assessment](../security/r-03-financial-boundaries-2026-11-12.md).
Other payload/telemetry/cache and independent security/operations/provider
acceptance remain open; no financial onboarding or live money movement is implied.

## R-03 diagnostic export/cache slice (2026-11-12)

E-R03-006 fixes reserved-field log export, malformed-event isolation, Vary
preservation and private policy for new-cookie responses. Public cache behavior
and genuine HTTP correlation remain covered. Full backend/broker, focused SDK/
ASGI and real-API cookie browser checks pass. See the
[diagnostic/cache assessment](../security/r-03-diagnostic-cache-boundaries-2026-11-12.md).
Frontend SSR/export and remaining provider/CI controls plus deployed collector/
CDN and independent acceptance remain open; R-03 stays in progress.

2026-11-12 — R-03 frontend server boundaries (E-R03-007). Normalized API path
scope, fixed session/configuration errors and private locations fallback. 31 unit
checks, clean lint, typecheck/build and two real-API cookie/SSR browser checks
pass. No backend application or schema changes. See
`docs/security/r-03-frontend-boundaries-2026-11-12.md`. Provider/CDN/collector,
CI/lifecycle and independent security acceptance remain open.

2026-11-12 — R-03 workflow actions (E-R03-008). Fixed R03-S12 mutable
upstream action references in both pipelines; official commit resolutions,
YAML-aware check with hashed parser, weekly Dependabot and bounded job runtimes.
46 focused CI/model/SMTP/push checks pass, nine database cases explicitly excluded;
actionlint and fresh parser install pass. No application behavior changed.
Secret/history/image/lifecycle, actual GitHub/branch/environment acceptance,
remaining provider payloads and independent review stay open. See
`docs/security/r-03-workflow-actions-2026-11-12.md`.

2026-11-13 — R-03 secret/history and image gates (E-R03-009). Owner-authorized
scrub removed three obsolete values from all 13 backend branches and the local
stash; exact leases, all-object checks and clean post-scrub scans verified.
Development tip source unchanged; engineers must resynchronize. Added complete
history/canary and digest-specific deployment vulnerability gates with pinned
tools/private summaries. 44 focused checks, actual canary and YAML/actionlint
pass. Cached unlabelled image is correctly blocked; no candidate approval.
GitHub retained copies, revocation, candidate remediation, lifecycle/provider
and independent/repository/CD acceptance remain open. See
`docs/security/r-03-secret-image-review-2026-11-13.md`.

2026-11-13 — R-03 runtime image remediation (E-R03-010). Digest-pinned patched
Alpine 3.24 and removal of unused installers/system database tooling give two
locally clean Linux amd64 candidates. Backend standard Docker build, frontend
container compilation/staged runtime assembly, real image DB/migration/startup,
and two actual-container browser journeys (23.2s) pass; 44 CI/scanner checks pass.
Temporary VFS disk pressure was cleaned up; dedicated build capacity is required.
App dependency locks, UI/API/schema/Compose ports unchanged. Hosted full frontend
Dockerfile/push/deploy, arm64, remaining lifecycle/provider/protection/revocation
and independent acceptance remain open. See
`docs/security/r-03-runtime-images-2026-11-13.md`.

2026-11-13 — R-03 local worker recovery (E-R03-011). Data-preserving restart of
the existing RabbitMQ node restored worker control readiness and an active
critical consumer. Health/restart count stayed stable over 174.9s; temporary
instrumentation absent. Thirteen isolated real broker regressions passed in
51.08s, including offline publication, duplicate fencing, restart/redelivery,
dead letters and lane/publisher isolation. No application code/ports/credentials,
volumes or durable task data changed. This resolves E-R03-010's local operational
follow-up; hardened-image worker, managed failover, lifecycle/provider/protection
and independent launch acceptance remain separate.

2026-11-13 — Payluk staging reopened (E-C02-003). Merchant read access and synthetic buyer/seller onboarding/lookup/verification passed; repeated runs reuse mappings. Strict customer adapter, private fenced lab journal and HMAC verifier have 90 focused passing checks. Next: PostgreSQL-owned provider identity and durable authenticated intake/canonical lookup, followed by sandbox collection. Timer, commission/waiver/reversal, item and quantity isolation, NGN 1000 minimum, delivery and bank refund gaps remain explicit provider blockers. No financial execution enabled; R-03 launch work remains open.

2026-11-13 — E-C02-004 adds PostgreSQL ownership/consent/create fences and encrypted durable staging callback intake. 126 focused and 498 nonintegration checks pass, as do fresh migration/rollback guards and Compose validation. Both flags and financial execution stay off. Next: canonical lookup and durable worker reconciliation, then approved consent UI and sandbox collection after merchant/callback setup and partner policy acceptance. See docs/commerce/payluk-owner-briefing.md.

2026-11-14 — E-C02-005: checkout activation resolved; actual staging Test Bank
collection and independent funded-escrow read pass. Application binding, real signed
callback delivery, browser acceptance and DEC-01 financial contract remain pending.
Merchant ID is not required for API authentication or checkout.

2026-11-14 — E-C02-008: owner confirms real signed escrow-created intake and
canonical worker verification. Read-only capture validation now checks separate
buyer/seller scopes, escrow token, checkout reference, exact money and funding time.
Next: durable backend-owned order/attempt binding and safe dispatch/recovery bridge.
No application financial execution or DEC-01 acceptance inferred.

2026-11-14 — E-C02-009: durable encrypted single-line order/attempt/customer/quote/
escrow provenance now implemented. Multi-line pooling rejected. Next: durable
create/session dispatch, shared-budget capture collection and stock/ledger bridge.
C-02 and financial-policy acceptance remain incomplete.

2026-11-14 — E-C02-010: internal durable checkout-session dispatch/recovery and
finite-label monitoring implemented. Unknown claims never auto-repost. Next:
escrow-create fence and shared-budget capture/coordinator bridge. No application
payment enablement, multi-item financial acceptance or approved UI completion inferred.

2026-11-14 — E-C02-011: internal escrow-create fencing, canonical binding and
shared account budgeting for create/read/session initiation implemented. Names
replace internal IDs in checkout descriptions; committed responses correlate
orders. Next: durable budgeted capture checkpoints and stock/ledger bridge.
Paid delivery, multi-item/quantity, financial-policy and approved UI acceptance
remain pending; no application payment enablement inferred.

2026-11-14 — E-C02-012: signed-source discovery and durable two-read capture
checkpoints implemented behind default-off capture gate. No stock/ledger mutation.
Next: explicit financial application through the trusted coordinator and recovery
checks; audited resolution, provider policy/capacity and approved UI remain gated.

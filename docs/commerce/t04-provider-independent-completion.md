# T-04 provider-independent completion

T-04's local cancellation/dispute contracts are implemented. This does not activate
custody, bank refunds, payouts or a staff account. Overall live acceptance remains
pending the named module/provider/policy boundaries below; none is silently skipped.

| Requirement / capability | Local implementation | Remaining acceptance boundary |
| --- | --- | --- |
| CAN-02/03/04 | Exact cancellation quantities; cancel-now or original 24-hour wait; early buyer cancellation; immutable price-only revised deals and explicit acceptance; exact packing rechecks | T-05 verified refunds and eligible stock restoration; E-05 external notifications |
| Affected quantities in fulfilment | Finalized cancellations are excluded from one final remaining shipment. Immutable packing scopes, stale-token checks, rechecks after quantity changes and exact handover quantities prevent accidentally delivering canceled quantities | Multiple shipments/separate handover windows remain DEC-06; an unresolved seller-response wait blocks physical dispatch/collection until resolved |
| CAN-05 | Post-dispatch ordinary cancellation stays unavailable; disputes remain accessible | Exact stop/return and delivery-cost policy remains open; carrier execution requires DEC-03 |
| DSP-01/02 | Formal item/quantity cases; scoped proceeds holds or truthful shortfall review; linked conversation cards; private encrypted discussion and metadata-free photo evidence | Documents/videos are unsupported; private staff access is authorized only through the E-04 seam |
| DSP-03/04 | Counterparty-accepted outcome agreements; stale-activity protection; immediate support requests and original 48-hour escalation without a winner | Financial outcome execution is T-05; E-05 delivers notifications |
| DSP-05/06 | Immutable human per-item decisions; encrypted reasons; 48-hour original review window; participant new-context/evidence review requests; human acceptance/rejection; superseding decisions; durable deadline audit without money movement | E-04 must install real server-side staff authorization and its workspace. Staff routes default-deny; buyer/merchant roles cannot grant adjudication power |
| PAY-03/05 release coverage | Configurable local authoritative quantity/version/causal-time source; confirmed unaffected quantities and deadline eligibility; exact conserved unheld proceeds; stale approval rejection and safe fresh-intent enqueue before any provider call | Signed custody approvals/adapters remain user-deferred. Disputed/canceled/repriced quantities stay held until T-05 records verified settlement outcomes |
| DSP-07/08/09/10 | Versioned case outcomes specify return-required/no-return/keep conditions; refund allocation and fault-based charge contracts are preserved | T-05 implements merchant change-of-mind policy snapshots, return logistics/receipt clocks and stock outcomes; decision readiness is not a completed return |
| DSP-11/12 | Case UI explicitly excludes bank-detail collection and never claims a bank credit | T-05 secure account-name confirmation and financial partner refund execution |

## Human decision and review contract

`human_decisions.Authority.authorize(db, actor, case, action)` is the server-owned
E-04 integration seam. `AUTHORITY` defaults to `None`. No cookie role, merchant
ownership, verified email, request field or model response grants support power.
Active staff authorization is checked before and after the order lock; an actor
who is the case buyer/store owner cannot adjudicate their own case.

A staff decision must pin the current opaque case version and decide every exact
case item once. It stores encrypted rationale, immutable item outcomes and the
original 48-hour review deadline. A participant can request review before that
deadline with new context and optional scoped new evidence references. Requests
hold affected funds while awaiting assessment; accepted requests continue the
hold until a superseding human decision. Rejection preserves the original clock.
A superseding decision requires accepted reviews and no unassessed requests,
records the earlier decision as its target, and starts its own visible review
window. Each party gets one request per decision, with canonical command retry.

The durable `commerce.dispute.review_due` handler records elapsed time only. Late
workers cannot reset clocks or select a winner; reads project the current state.
After a mutual agreement, overriding it requires a new explicit support request.
A human decision routes further disagreements through its review workflow rather
than allowing a party agreement to bypass the decision window. Participants see
both original rationale and the human assessment of their review request.

E-04 owns actual staff grants, assignment/search screens and operational audit of
staff access. T-04 supplies guarded read/decision/review/evidence APIs and tests
with a synthetic server-side authority; it does not ship a fake staff login.

## Physical and financial quantity separation

A financial dispute holds proceeds, not an invisible change to the parcel. The
packing plan excludes active cancellation quantities; the actual handover proof
records exactly the final quantities packed. It never confirms quality. Changes
after packing require another immutable check before dispatch or pickup. Ordinary
post-dispatch cancellation remains blocked while its policy is open.

A pending seller-response wait may still restore the original deal. Packing the
remainder is permitted, but final physical dispatch/handover waits until the
request resolves. This preserves the existing single-shipment policy and avoids
silently promising a second parcel or pickup window.

`DISPUTE_COVERAGE_ENABLED` controls the local source, enabled by default; provider
adapters remain separately gated. Coverage includes immutable receipt/cancellation/
dispute/human-review records and exact handover scope. Versions are deterministic
and change with relevant activity and elapsed release windows. Observed time pins
the latest causal fact/deadline, so an earlier provider approval cannot authorize
later eligibility. Partial proceeds allocate the exact unheld remainder, preserving
every kobo even when complementary fractional amounts would both round upward.

Case agreements/decision readiness never clear disputed funds. T-05 must record
verified refund/return/settlement outcomes before those quantities are eligible.
Unrecognized refund journals fail closed, rather than guessing a quantity.
Before provider submission, stale local intents are canceled and a fresh eligible
intent is enqueued. Submitted/uncertain operations retain T-03 reconciliation gates.

## Next implementation

T-05 can build its provider-independent return/refund lifecycle against these
case/decision/version contracts. E-04 subsequently supplies staff authorization
and the human workspace. Provider onboarding, external notifications, post-dispatch
cancellation and multiple handover policies retain their recorded boundaries.

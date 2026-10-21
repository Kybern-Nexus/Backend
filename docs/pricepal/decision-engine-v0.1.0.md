# PricePal deterministic engine — first implementation slice

2026-10-21. Engine version `pricepal-v1`. P-01 remains in progress: verified
same-store purchase/outcome history, comparable-price provenance and merchant-defined
quantity incentives still need source adapters and acceptance evidence. Unknown
context is absent; it is never replaced with invented history or unverified chat.
No conversational model, deal card, acceptance, reservation or payment is supplied
by this slice. The existing conversation UI is unchanged.

## Trusted boundary and commands

`api/modules/pricepal/engine.py` is a pure exact-integer-kobo evaluator. It imports
no model provider, database client, network client or conversation text. A server
snapshot contains the current quoted asking total, ceiling-rounded private total,
negotiability, verified stock scarcity and optional trusted purchase count.
Purchase count is deliberately unknown in the current database adapter; zero
cannot be inferred from missing integrations. Two prior completed purchases is the
version-one loyalty threshold; a verified zero count permits introductory reasons.
Neither inference nor a client can supply a count or change merchant permissions.

Authenticated buyers can POST
`/api/v1/conversations/negotiations/{id}/evaluate` with:

```json
{
  "client_id": "a-new-uuid-for-this-command",
  "expected_epoch": 1,
  "policy_token": "defaults-v1:0:0",
  "bid_total_minor": 81000,
  "ready_if_approved": false,
  "consent_to_wait": false
}
```

Omit bid_total_minor for a last-price request. Read current epoch/policy_token from
conversation detail. All booleans and prices are strict; unknown fields (including
history, learning, competitor claims, floors and chat instructions) are rejected.
The existing HTTP-only session, Origin/CSRF, no-store and 64-KiB conversation
request boundary apply. A merchant cannot submit a buyer bid. Other-store/buyer
principals cannot access this negotiation.

The service locks store → conversation → negotiation → product → variant, refreshes
current controller authority, revalidates publication, selection, quantity and stock,
and holds locks through decision recording. No external inference occurs inside
this transaction. P-02 must perform its network work outside the transaction and
recheck current epoch/policy/catalog before committing proposed actions.

Every new evaluation advances the controller epoch. A client UUID retry returns the
same immutable recorded decision; different content under that UUID returns 409.
A replay includes controller_epoch_current=false after another control action;
this flag describes controller epoch only, not catalog freshness or valid offer
terms. Every future commercial action must validate current facts independently.
Lost-ack retries must preserve the original payload and UUID. Concurrent identical
commands serialize to one record; stale distinct commands fail rather than consume
another concession. All writes/review consent/epoch changes roll back together.

## Version-one numerical strategy (DEC-13)

All ratios use integer arithmetic. There is no floating-point price calculation.

- Firm/balanced/flexible styles allocate 1000/2500/4000 basis points of available
  headroom, respectively, to a target concession. Headroom is asking minus private
  floor, not a percentage discount off the floor.
- Ordered priority weight is 5, 4, 3, 2, 1. Protect-margin subtracts 100 times weight
  from that budget; closing-sales adds 100 times weight. Verified introductory or
  loyalty context adds 150 times weight when that priority is enabled. These are
  within-price-range concessions, not gifts, shipping benefits or invented perks.
- Current verified available shared stock no greater than twice selected base
  quantity reduces budget by 1000 bps. The buyer reason says current availability;
  it never invents replenishment dates or discloses exact stock.
- Clamp budget to 0..6000 bps. Target = asking minus floor(headroom × budget/10000).
  Initial counter uses half that concession. This keeps all automatic prices inside
  the merchant's range, including a zero-headroom or one-kobo product.
- A bid reaching target can authorize a price; meeting the floor alone cannot.
  Price is never above the buyer's bid, current counter or asking total. This
  closes a suitable sale without artificially prolonging bargaining.
- A new high bid moving at least ceil(1% of asking), minimum one kobo, earns half
  the remaining gap toward target, rounded toward target. The high-water bid is
  persisted. Repetition, dropping and returning to an old bid, and repeated
  last-price requests earn no movement concession. Subthreshold movement updates
  the high-water mark and grants no concession.
- A version/policy/stock-context fingerprint partitions price memory. Changed
  catalog authority or a seller control cycle resets stale calculations; old
  counters are not binding offers. A new decision never changes the catalog floor.
- Raw quantity counts do not justify larger-order discounts (a gram is not a bag).
  That priority needs a merchant-defined eligibility threshold in a later slice.

These are conservative engineering defaults for evaluation, not measured conversion
optimization. They are named/versioned for future changes and auditing. They do
not waive any merchant permission. Real sales calibration and merchant-facing
explanation/preview controls remain follow-up work.

## Below-minimum screening and seller review

Default merchant range remains zero. A configured range is additionally capped at
500 bps (5%) of the private total. Compare gap × 10000 <= floor × effective range
exactly; a rounded percentage never broadens eligibility. Audit retains gap amount,
ceiling-rounded bps, effective range and intent score; none enters buyer output.
A wide gap receives an authorized counter without seller interruption.

A validated product/quantity selection contributes 2 intent points, explicit
ready_if_approved contributes 3, and meaningful bid movement contributes 2.
Threshold is 5 and readiness is mandatory. First-time buyers can qualify through
their specific selection plus readiness, without history. This is a minimal
screening signal, not evidence of payment or a guarantee of purchase. Repetition
never adds points. No chat sentiment or claimed loyalty is evidence.

Inside the range, request readiness first, then consent to wait. Only strict true
for both can create a pending review in the same transaction, through D-04's review
command. Repeated UUIDs cannot create another review. Pending review blocks further
automatic actions. The buyer retains the separate explicit request-seller path
regardless of automatic screening. Review approval remains seller-only; engine
eligibility cannot authorize a below-minimum price. Approved conditions/exception
scope, expiry and revocation must be checked by P-03 before any offer is issued.
This engine does not silently turn existing approvals into a deal.

## Public projection and private audit

Only PublicDecision is safe for public generation: finite action/reason codes,
authorized price total and stock_secured=false. The service adds identifiers,
controller epoch and explicit creates_offer=false/creates_agreement=false. Reasons
refer to selected quantity, merchant pricing, verified availability or verified
customer eligibility. P-02 will turn these into truthful contextual explanations;
no private snapshot, target, gap, threshold or audit goes into its public generator.
The public decision never calls a price final or claims a completed agreement.

The immutable PostgreSQL pricepal_decisions ledger stores request, rolling memory,
policy/catalog fingerprint and internal audit. These columns contain commercially
private data, are not public DTOs, and require database access controls/backups.
They are not claimed to be application-encrypted. Only the owning merchant can GET
`/api/v1/conversations/negotiations/{id}/decisions/{decision_id}/audit`; the buyer
cannot. Audit exposes the evaluated buyer offer and private gap/screening basis
for seller review. Other negotiation/store IDs are rejected. Retention and audit
export governance remain release work. SQL UPDATE is forbidden; parent cleanup
can cascade-delete records. Metrics/traces use finite negotiation.evaluate labels;
no prices, text, user/store IDs or decisions are metric labels.

Migration p01c943fa20ab adds the ledger; downgrade removes only this slice's table.
This is backend source work: the already-running development API image has not
been rebuilt for this slice. P-01 is not verified complete or pushed by this work.

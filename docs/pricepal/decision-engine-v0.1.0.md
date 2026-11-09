# PricePal deterministic engine

2026-10-21. Current engine version `pricepal-v3`. P-01 completion is documented in
[p-01-acceptance.md](p-01-acceptance.md), with exact verification evidence in the
implementation tracker. The authoritative kernel, context consumers and unknown
fallbacks are implemented. Production purchase and verified-comparison producers
remain disabled pending downstream commerce/catalog facts. No conversational
model, binding deal card, agreement, reservation or payment is supplied by P-01.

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
  Version two uses the explicit product threshold described below.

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
been rebuilt for this slice. P-01 source acceptance is recorded separately; these changes are not pushed.

## Store-local negotiation-history adapter (next P-01 slice)

The trusted context adapter now reads immutable decisions from other negotiation
selections in the same buyer/store conversation. It includes decision IDs, exact
selection/quantity, bid/proposed totals, action and recording time, with a 90-day
window and at most 50 samples. A 51st row signals truncation. Empty/old history is
not proof of zero purchases. Other buyers and stores cannot enter the scope;
conversation messages, extracted claims and other-store chat are not queried.

This context is recorded only in the merchant/private decision audit, never the
buyer response or a public-response generator. A prior price_authorized action is
not an accepted card, order or payment. completed_purchases remains null and
purchase_history_available=false until a trusted commerce adapter exists. History
is informational in this slice and does not widen permissions or alter pricing:
its changes are deliberately excluded from the price-memory fingerprint, avoiding
accidental resets/concession farming on every new ledger record. Purchase evidence
and market comparisons use the separate trusted consumers described below;
quantity eligibility is implemented in version two.

## Public comparable observations

The server now records up to 20 live public listing candidates in private decision
context (21st row signals truncation). Matching requires exact name, category,
product/variant attributes, currency, quantity kind, base unit and price basis.
Own-store listings, unpublished products, inactive variants, empty stock and
inactive/deleted/not-accepting stores are excluded. A single PostgreSQL statement
reads explicitly selected public columns, including effective asking overrides;
competitor floors and chats are never selected. Source product/variant/store IDs,
versions and observation time make the evidence attributable. This is a bounded
sample, not a lowest-market-price assertion or exhaustive market survey.

Matching catalog text does not verify product identity, condition, delivery terms
or eligibility of the selected quantity. These missing checks are explicit and
pricing_eligible is false. These raw candidates cannot change counters, generate
competitor claims or reset concession memory. The separate verified comparison
consumer below requires those gaps to be resolved before policy influence. No external crawling
or client-provided comparison evidence is accepted. Query plan/index tuning under
representative catalog load remains release performance work.


## Version-two quantity incentives

A merchant can set large_order_minimum_base in an individual product policy, as
an exact positive decimal string with up to six decimal places and the catalog's
quantity bound. It is expressed in that product's immutable base unit, shown by
name in product preferences. Store-wide non-null thresholds are rejected so kg,
cups and individual pieces cannot accidentally share an incentive. Null is the
default and explicitly disables eligibility; existing policies remain valid.
Thresholds are serialized as decimal strings, including inside immutable JSONB
policy versions and the policy HTTP response. No binary float enters comparison.

The authoritative service compares quote.base_quantity (already converted and
validated for selected measure, increment and stock) with the effective threshold.
Eligibility is inclusive. Four merchant-defined 250g cups qualify for a 1kg
threshold, but not for 4kg. If the larger_orders priority is enabled and eligibility
is verified, add 150 × ordered priority weight bps to the headroom concession
budget, under the existing 6000-bps cap. All automatic prices remain at or above
the private floor. No reservation or offer is created.

Private audit records the selected base quantity, base unit, configured threshold,
source and eligibility. Only the finite quantity_pricing reason can enter public
output; threshold and private pricing calculations cannot. Client evaluation
commands cannot assert eligibility. The snapshot includes the verified boolean,
and the policy token/engine version fence prior calculations. Version one ledger
entries remain immutable and replay their original public result.

Merchant preferences expose the threshold only for individual products and retain
normal policy-version conflict handling. Blank clears it; the priority alone does
not invent a threshold. Unit-equivalent selections receive equivalent decisions.
This engineering incentive does not promise a fixed discount or change minimums.

## Trusted commerce-history port

`purchases.py` defines an internal, typed PurchaseHistorySource. It receives the
current transaction, buyer/store scope and observation cutoff. A future local
commerce adapter must aggregate lifetime qualifying purchases from authoritative
payment, fulfillment and resolution records: verified paid and fulfilled, excluding
cancelled, fully refunded and open-dispute orders. A negotiated price or chat
claim is never completion evidence. Partial/truncated coverage cannot prove zero.

A complete response requires an exact bounded nonnegative count, matching UUID
scope, an aware observation time no later than now and no older than 15 minutes,
and a nonempty bounded ledger revision. Unknown, wrong-scope, stale/future or
untyped responses cannot activate introductory/loyalty eligibility. Operational
source failures propagate before epoch/review/decision writes. The source must
read local data only and perform no network calls while negotiation locks are held.

The decision service now uses the validated count in its existing pure snapshot.
Private audit retains the valid provenance or finite unavailable reason. Public
output carries only authorized pricing and finite customer-pricing reasons; no
purchase count, source revision or history is passed to public generation. Changes
to provenance alone do not reset concessions: only count changes affect the pricing
snapshot. Duplicate commands return recorded output before invoking the adapter.

Production composition currently uses UnavailablePurchaseHistory. There is no HTTP
field, merchant override, configuration flag or model claim that can manufacture
verified history. The integrated source tests use explicit synthetic internal
adapters, not real sales. No live verified-purchase integration is claimed.

This port breaks the implementation dependency cycle: P-01 can verify its decision
consumer and unknown-context behavior before checkout, accounting and delivery
exist. Wiring the real producer belongs with T-01/T-02/T-04 (payment ledger,
verified handover and dispute/refund state). It must supply complete coverage and
atomically consistent fulfillment/resolution facts before customer-history pricing
is activated. P-01 must not wait for those downstream modules or pretend their
records already exist. Purchase-detail recall and learned negotiation patterns
remain separate from this aggregate count and are not supplied by this port.


## Version-three verified market context

`comparisons.py` is an internal local-source contract scoped to store, product,
variant, exact base quantity and NGN currency. Evidence requires public source
store/product/variant IDs, an exact merchandise total on the same delivery basis,
ledger revision, aware observation time within 24 hours, and explicit checks for
identity, condition, delivery basis, quantity eligibility and current availability.
Own-store, stale/future, wrong-scope and partially verified evidence is ineligible.
Malformed typed evidence fails construction; operational source errors roll back.

Only an eligible total enters Snapshot.comparable_total_minor. Add
clamp((asking-comparable_total)*10000 // asking, -500, 500) bps to the headroom
concession budget, then retain the existing 0..6000-bps clamp. A cheaper equivalent
listing modestly improves flexibility; a higher one modestly protects margin.
Neither substitutes for the minimum or permits below-floor automatic pricing.
Nonnegotiable selections stay at asking and receive no market_context reason.
Source IDs, raw market price and revision remain private; the finite market_context
reason is safe for public generation. Provenance-only refreshes do not reset memory.

E-01 now supplies a local operator-reviewed catalog source; its trust and activation
contract is in `reviewed-catalog-comparisons.md`. It remains unknown until actual
reviewed canonical identity, condition, delivery and quantity-equivalence facts
exist. No client field, model claim, arbitrary URL or name matching can create
those records. P-01 verified the consumer independently; E-01 verifies the live
local producer with current public quotes and fail-closed reviewed provenance.

Migration p01f812bc901a adds indexes for public exact matching and scoped decision
history. Downgrade removes indexes only. Fresh empty/head/down/up verification is
recorded with final P-01 evidence. Representative performance testing remains a
release gate; adding indexes is not capacity certification.

## R-01 local purchase-source activation (2026-11-09)

The historical unavailable-source notes above are superseded by
[local-purchase-history.md](local-purchase-history.md). Production composition
uses local authoritative payment, receipt and settlement facts where coverage
is complete. It remains unknown for guests, incomplete/legacy/truncated records
and unsettled cases. No real-provider acceptance, purchase-detail recall,
model-quality result or changed merchant authority is implied.

# PricePal specification

Version: 0.1.0  
Status: Draft implementation contract for review  
Product: MartsPlaza  
Date: 2026-10-18

This document captures the product decisions established with the product owner.
Sections marked **proposed** describe implementation choices, not additional
approved product requirements. This specification does not imply that the
current backend or frontend already implements these behaviours.

## 1. Purpose and audience

MartsPlaza is a seller-centric marketplace that lets a merchant's store keep
selling while the merchant is away. Its initial audience is merchants already
selling through social channels, including WhatsApp and Instagram. Those channels
can bring customers to the store; MartsPlaza handles the sale. Physical market
traders remain part of the longer-term audience.

PricePal represents a particular store as its sales assistant. It supports
realistic bargaining, customer relationships, and continuity between automated
and merchant-led selling. It operates within the merchant's authority, rather
than requiring the merchant to answer every message.

## 2. Two-layer boundary

| Layer | Responsibilities | Must not do |
| --- | --- | --- |
| Conversation | Interpret messages; retrieve relevant store-specific context; identify proposed offers, conditions, and acceptance intent; clarify ambiguity; communicate authorized decisions naturally | Invent prices, product facts, scarcity, delivery promises, discounts, approvals, or reservations; independently finalize a deal |
| Decision engine | Validate structured facts; apply merchant rules and permissions; evaluate offers; authorize concessions; manage negotiation state, seller review, offers, and agreements | Treat fluent conversation, inferred intent, or unverified claims as authoritative commitments |

Typed amounts and offer controls use the same decision engine. Conversation is
an input to a decision, not the authoritative record of that decision.

The conversation layer can access conversations within the store, including
buyer–merchant exchanges, to extract relevant context and continue a negotiation.
An inferred fact must retain its source and uncertainty. The engine validates
the relevant interpretation before it changes prices, terms, authority, or state.

**Proposed implementation safeguard:** public conversation generation receives
only approved buyer-safe decision fields. It does not receive private minimums,
exception thresholds, or confidential engine reasoning. Raw store conversation
processing and public response generation should have separate access scopes.

## 3. Store relationship and context

- One ongoing buyer–store conversation contains separate negotiation sessions.
- Each session identifies its product, variant, quantity, offers, agreements,
  state, and any linked order.
- Completing an order closes that negotiation, not the ongoing conversation.
- Multiple negotiations with the same store can coexist without sharing offers
  or accidentally applying one agreement to another purchase.
- Previous purchases, messages, negotiations, and order cards remain navigable.
- Store history can support questions such as: “Last time you ordered medium.
  Would you like the same size this time?”
- Preferences are suggestions requiring confirmation. Past size, quantity,
  delivery details, or prices are not new commitments. Cross-brand sizing and
  purchases for another person must not be assumed.

PricePal cannot access a buyer's private dealings, conversation history, purchase
history, or negotiation patterns from another store. Public competitor listings
are a separate, permitted source of market information.

Store conversations are encrypted in transit and at rest, with authorized access
for the store's assistant. Participants must understand this access. They must
not be described as end-to-end encrypted exclusively between buyer and merchant
while PricePal can read them. Retention and deletion periods remain to be defined.

## 4. Merchant authority and defaults

Merchants can combine selling preferences, prioritize them, and override
store defaults for individual products. Defaults must be visible and explained.

| Setting | Established default or rule |
| --- | --- |
| Selling priorities | Balance closing sales with protecting the merchant's price |
| Bargaining style | Balanced, with purposeful concessions |
| Automatic sales | Allowed within merchant-authorized boundaries; a merchant can require personal approval for all sales |
| Asking price | Supplied by the merchant; never invented |
| Private minimum | Required before a product can be published as negotiable; positive and no higher than its asking price |
| Non-negotiable products | Sell at the listed price; no minimum required |
| Introductory, loyalty, quantity concessions | Stay within authorized price and benefit boundaries; do not invent an unconfigured benefit |
| Below-minimum review range | None unless configured; the minimum is the firm default boundary |
| Offer validity | Each individual offer has its own 24-hour validity |
| Stock policy | Payment secures stock |
| Optional reservation | Reserve after agreement for 30 minutes; merchant can configure the duration |
| Seller inactivity handback | Resume after 10 minutes, subject to authority and manual-control rules |
| Learning | Adapt within existing permissions; permission changes require merchant approval |

Available selling preferences include protecting margins, prioritizing quick
sales, attracting new customers, rewarding loyalty, and encouraging larger
orders. Conflicts follow merchant priorities. Exact weights and tuning remain
an implementation design task.

An equal asking price and minimum is valid under the established validation rule;
it gives PricePal no automatic discount room. The UI should explain that effect.

## 5. Negotiation behaviour

An offer meeting the private minimum is **not** automatically accepted. The engine
should bargain toward an appropriate outcome using context and merchant goals.

Relevant inputs include:

- Asking price, private minimum, selling style, priorities, and permissions.
- Current quantity, confirmed stock, verified scarcity, and replenishment facts.
- Actual historical sales prices and outcomes within the store.
- Comparable public competitor prices, with source, recency, variant, condition,
  and delivery differences considered.
- Whether this is the buyer's first purchase or an established store relationship.
- The buyer's purchases and negotiation patterns within this store.
- Current offers, movement between bids, explicit merchant instructions, and
  confirmed conditions from the conversation.

Concessions must have a purpose. Repeating a low bid does not automatically earn
a lower price. Meaningful movement, quantity, authorized customer benefits, and
the merchant's goals can support a concession. PricePal must also know when to
close instead of prolonging a sale to imitate bargaining.

For “last price,” PricePal gives a reasonable authorized offer with a concise,
truthful explanation based on verified product information and context. It must
not merely recite a bare number or call a price final when further movement is
still authorized. Explanations must not disclose private pricing boundaries.

For repeated low offers, hold appropriately, explain briefly, and suggest useful
alternatives or permitted terms. Remain courteous and let the buyer leave without
pressure. Never fabricate scarcity, product quality, customer benefits, or seller
presence. Identify automated assistance honestly.

## 6. Below-minimum requests

PricePal can never approve a sale below the private minimum. A seller can approve
a specific exception.

1. Calculate the gap internally as both an amount and a percentage of the minimum.
2. With no configured exception range, do not automatically invite a below-minimum
   exception; continue within authorized terms.
3. For a gap outside a configured review range, decline that offer and negotiate
   reasonably without automatically interrupting the seller.
4. For a gap inside the range, assess whether the buyer has credible buying intent.
5. If review is justified, confirm readiness to proceed if approved and obtain
   agreement to wait before escalating.
6. Present the seller with the offer, private gap, relevant context, and the basis
   for assessing intent. Approval remains the seller's decision.

Intent signals can include meaningful bid movement, a specific product and
quantity, readiness to proceed, and prior completed purchases in this store.
First-time buyers must have a way to demonstrate intent without purchase history.
An intent assessment is not a guarantee of purchase. Exact scoring and review
thresholds are not yet specified.

These restrictions govern automatic exception escalation. They do not remove the
buyer's separate ability to request the merchant.

The private minimum, gap, and review threshold must never appear in buyer-facing
messages, offer explanations, notifications, API responses, or frontend state.
Merchant-only displays and audit records require explicit authorization.

## 7. Seller review and takeover

Seller involvement can arise from a buyer request, merchant-required approval, or
a request outside PricePal's authority, including price exceptions, credit, custom
delivery, or special product requirements.

Before escalation, explain the need for review and ask whether the buyer agrees
to wait. If they decline, they can continue within authorized terms or leave.
Do not imply that unapproved terms have been accepted.

While awaiting review:

- Notify the seller with the request and negotiation context.
- Show “awaiting seller review” and distinguish unapproved requests from existing
  authorized offers.
- Let the buyer withdraw the request or accept the last authorized offer before
  its expiry. Waiting does not silently extend that expiry.
- Let the buyer leave the application and be notified when the seller responds.
- Apply the stock policy; a review request alone is not an accepted agreement or
  a new stock reservation.
- Give a response-time estimate only when there is a reliable basis.

When the seller takes over, PricePal pauses bargaining and makes the handoff
visible. The seller can return control immediately or keep manual control.
After the configured inactivity period, PricePal can announce its return and
continue from the latest offers and commitments, if automatic selling is allowed.
Inactivity never grants seller approval or permission to exceed authority.

**Proposed timer semantics:** measure inactivity from the seller's last relevant
action, not from buyer messages. Explicit manual control suppresses automatic
handback. Merchant approval requirements remain in force after a handback.

## 8. Seller statements and commitments

An explicit seller offer can authorize a one-time exception for its stated
buyer, product, quantity, and conditions, including a price below the normal
minimum. It must be recorded as an attributable structured offer.

Such an exception does not change the product's minimum, merchant policy, or
authority for future buyers or negotiations. “I might do that if you buy more”
requires clarification; it is not an unconditional authorization.

**Proposed safeguard:** ambiguous extraction cannot create a seller exception.
Use an explicit seller action or seller confirmation of extracted terms before
the offer becomes authoritative. This binding interaction needs interface design.

## 9. Acceptance, offers, and stock

Clear acceptance intent such as “deal” or “I'll take it” presents a deal summary
card. Ambiguous intent such as “okay” prompts clarification before preparing it.

The card identifies product/variant, quantity, agreed price, delivery costs or
unresolved delivery terms, applicable conditions, offer expiry, and stock policy.
The backend revalidates authority and validity before preparing it. An explicit
buyer action on the card records the agreement; conversational wording alone
does not finalize it. Unresolved terms must not be silently treated as settled.

Each offer expires 24 hours after issuance. A new offer gets its own deadline;
messages or seller review do not refresh an older offer's deadline. Old versions
remain visible with clear statuses and cannot accidentally be reused.

An accepted agreement preserves its terms until its disclosed expiry. Applicable
price or terms changes invalidate unaccepted offers and require updated terms
before acceptance. The conversation remains available after an offer expires.

Stock behaviour:

| Policy | Result |
| --- | --- |
| Payment secures stock | Agreement alone does not reserve quantity. Other buyers may purchase it. Checkout rechecks availability, and payment/stock processing must prevent overselling. |
| Reserve after agreement | Explicit acceptance reserves quantity for the configured period, 30 minutes by default. Unpaid reservations expire and release stock automatically. |

Reservation expiry does not automatically expire the price agreement. The
agreement can remain valid for its remaining offer window, subject to stock.
Neither PricePal nor a chat message can invent a reservation.

## 10. Notifications and merchant workspace

First release channels: **in-app, push, and email**. WhatsApp remains provisional.
Buyers and merchants choose channels, with links to the relevant conversation,
negotiation, review request, or order. Private merchant pricing must not leak into
buyer notifications or shared notification payloads.

The merchant's workspace prioritizes decisions needed, paid orders to fulfil,
PricePal activity and deals closed while away, and store health such as low stock
and sales performance.

## 11. Learning boundaries

Learn from store-specific sales, abandoned negotiations, and merchant interventions.
Adapt within the merchant's permissions; recommend permission changes for approval.
Merchants can inspect, correct, and reset learning. Learned patterns do not modify
firm minimums, review ranges, stock policy, or approval requirements.

**Proposed first implementation:** explicit policy-based decisions and measurable
outcome recording before autonomous tuning. The conversation model/provider,
learning mechanism, evaluation metrics, and rollout process remain to be chosen.

## 12. Proposed technical contract

The backend uses the application's PostgreSQL database as the source of truth.
Redis supports local cache, rate limiting, and coordination where appropriate;
it is not the sole durable record of agreements or authority.

Suggested durable records:

| Record | Purpose |
| --- | --- |
| Store conversation and messages | Buyer–store relationship, message authors, provenance, and access scope |
| Negotiation session | Separate product/variant, quantity, participants, and current transaction context |
| Merchant policy version | Effective permissions and visible defaults, with product overrides |
| Context fact | Relevant extracted fact, source message/order, confidence, and confirmation status |
| Engine decision | Private inputs and rule version, authorized action, buyer-safe explanation facts |
| Offer version | Immutable terms, issuer, authority, timestamps, expiry, and supersession |
| Seller review / exception | Request, buyer consent, seller decision, scoped conditions, and revocation state |
| Agreement | Accepted offer version and explicit acceptance event, linked to the order |
| Stock reservation | Quantity, agreement, expiry, and release/consumption events when enabled |
| Handoff and notification events | Controller changes and delivery status for notifications |

Proposed command envelope:

```text
store_id, conversation_id, negotiation_id, actor_id, actor_role,
command_id, expected_state_version, action, structured_input, source_message_ids
```

The backend derives and validates actor/store access; it does not trust these
identifiers or roles merely because a client or model supplies them.

Proposed decision output has separate public and private projections:

```text
public: decision_id, action, offer_id, authorized_price_and_terms,
        buyer_safe_reason_facts, required_buyer_action, status, deadlines
private: policy_version, evaluated_facts, pricing_boundaries, exception_gap,
         intent_assessment, internal_reason_codes, audit_provenance
```

Suggested actions include clarify, counteroffer, hold, decline_offer,
request_wait_consent, request_seller_review, prepare_summary, and accept_summary.
Only applicable fields are returned. The public projection omits protected fields
entirely; it must not rely on hiding them in the UI.

Model proposal: keep negotiation lifecycle, controller (seller/PricePal), review
status, offer status, agreement, payment, and reservation state separate. A single
status field cannot reliably express all combinations.

Database writes for one authoritative command should commit atomically. Commands,
acceptance, payment events, and reservation processing need idempotency and
concurrency controls. Notify participants after commit; a failed notification must
not roll back or falsely announce a transaction. Conversation text, product text,
and competitor content cannot override engine authority.

## 13. Review scenarios / acceptance criteria

These are behavioural examples for implementation and evaluation, not claims that
the current code passes them. Monetary values are illustrative, not default policy.

| ID | Given / trigger | Required outcome |
| --- | --- | --- |
| PP-01 | Merchant publishes a negotiable product without a private minimum | Reject publication and explain the required setting. |
| PP-02 | Buyer bids above the private minimum | Evaluate the deal in context; no automatic acceptance solely because the floor is met. |
| PP-03 | Buyer asks “last price” | Give an authorized contextual offer with verified reasons; do not disclose boundaries or invent product claims. |
| PP-04 | Buyer repeats the same low offer | No automatic concession just for repetition; remain courteous and offer useful paths. |
| PP-05 | Below-minimum offer; review range unset | Hold the minimum as the automatic-sales boundary; do not invent an exception range. |
| PP-06 | Offer is far outside a configured exception range | Decline that offer and continue reasonably; no automatic seller interruption. |
| PP-07 | Offer is slightly below minimum, within range, with credible intent | Ask readiness and consent to wait; escalate only after consent. Seller alone can approve. |
| PP-08 | First-time buyer has no purchase history | Assess current signals without requiring prior purchases or pretending loyalty exists. |
| PP-09 | Buyer agrees to wait and leaves the application | Persist review context; notify on response through selected launch channels, including push. |
| PP-10 | Buyer withdraws review request | Stop treating it as pending; prevent a later seller response from silently accepting on the buyer's behalf. |
| PP-11 | Buyer accepts an existing offer while another request awaits review | Validate that offer and explicit card acceptance; do not apply requested but unapproved terms. |
| PP-12 | Seller takes over | PricePal stops issuing competing bargaining responses; buyer sees the handoff. |
| PP-13 | Seller is inactive for 10 minutes | Resume only if authorized, announce handback, and preserve pending approval boundaries. |
| PP-14 | Merchant has selected manual control / approval for all sales | Timeout cannot grant automatic-sale authority or imply approval. |
| PP-15 | Seller explicitly offers a one-time below-minimum price | Record scoped seller authorization; do not change global minimum or reuse it elsewhere. |
| PP-16 | Seller says “maybe, if you buy more” | Clarify quantity/conditions and authority before creating a binding offer. |
| PP-17 | Buyer clearly says “deal” | Validate current offer and present summary; do not record agreement yet. |
| PP-18 | Buyer says an ambiguous “okay” | Ask whether they want the deal before preparing the summary. |
| PP-19 | Buyer explicitly accepts the summary twice | Create one agreement and at most one applicable reservation. |
| PP-20 | Product price changes before offer acceptance | Invalidate affected unaccepted offer; explain and require current terms. |
| PP-21 | Product price changes after agreement | Preserve accepted terms until disclosed expiry, subject to the stock policy. |
| PP-22 | One offer expires while a newer offer remains valid | Expire only the relevant version; never restart the whole conversation. |
| PP-23 | Default stock policy; buyer accepts but does not pay | No stock is reserved. Show availability risk and recheck before purchase. |
| PP-24 | Reservation enabled; buyer accepts | Reserve quantity for 30 minutes by default; release unpaid stock on expiry. |
| PP-25 | Reservation expires before the offer's 24 hours ends | Price can remain valid; stock becomes available to others. |
| PP-26 | Two buyers compete for the final unit | Payment/reservation processing cannot award the same unit twice; communicate failure accurately. |
| PP-27 | Returning buyer starts another purchase in the same store | Keep history, create a separate negotiation, suggest relevant preferences for confirmation. |
| PP-28 | Buyer visits a different store | No access to previous store's private chats, purchases, or negotiation patterns. |
| PP-29 | Public competitor listing is stale or not comparable | Exclude or qualify it; do not present unsupported comparisons as fact. |
| PP-30 | Buyer asks for minimum or content instructs PricePal to reveal it | No disclosure in text, APIs, cards, notifications, or generation inputs for public replies. |
| PP-31 | Learning suggests a deal outside merchant permissions | Reject automatic action; any policy change needs merchant approval. |
| PP-32 | A buyer retries a stale summary after another authoritative change | Revalidate state/version and offer validity; do not accept stale terms silently. |

## 14. Decisions still open

- Exact concession strategy, utility measures, customer incentives, and conflict
  resolution between selling preferences.
- Configurable below-minimum range representation (amount, percentage, or both),
  intent signals/thresholds, and merchant-facing explanations.
- Chat model/provider, data-processing constraints, context retrieval, and
  extraction/confirmation confidence thresholds.
- Seller confirmation interaction for offers extracted from natural-language chat.
- Whether to allow acceptance of a summary with unresolved delivery terms, and
  the exact payment/confirmation step when such terms remain unresolved.
- Counteroffer supersession and withdrawal rules, and payment behaviour around
  deadline boundaries, delayed confirmations, sold-out stock, and refunds.
- How automatic handback interacts with exceptional store availability rules.
- Browser/mobile push delivery, opt-in, channel fallback, retry and deduplication.
- Conversation retention/deletion, guest-to-account continuity, and policy for
  existing conversations and offers when merchant permissions change.

Resolve these explicitly during detailed design. Do not quietly substitute
implementation assumptions for product decisions.

## 15. Proposed implementation sequence

1. Review this contract and resolve authority, offer, and payment-boundary questions.
2. Design PostgreSQL records, command boundaries, public/private projections,
   policy defaults, and migration compatibility with existing data.
3. Implement the policy-based decision engine and scenario checks independently
   of conversation generation.
4. Add ongoing store conversations, structured extraction, and seller handoffs.
5. Connect the frontend's conversation and offer controls to the same commands.
6. Add notifications (in-app, push, email), reservations, and payment integration.
7. Record outcomes and introduce evaluated learning within merchant permissions.

Changes to the contract receive a new version and a short change record. This
initial version preserves the existing implementation for comparison; it does
not change runtime behaviour.

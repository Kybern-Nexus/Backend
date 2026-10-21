# P-03 offers and explicit merchandise agreements

Immutable offers belong to a buyer/store negotiation selection. Each issuance
gets its own 24-hour expiry. A PricePal decision is a source of authorized pricing,
not an agreement. The buyer can request an offer from a current decision; only the
seller can reconfirm an approved review's exact conditions or explicitly supply a
scoped price and conditions to issue a seller offer. Direct issuance does not
fabricate a buyer review request or waiting consent.
That explicit new seller confirmation authorizes the scoped offer for a fresh day;
it does not silently extend a previous offer or change the catalog minimum.
Revoking the source approval before acceptance makes the seller offer unavailable.

## API and authority

- GET /api/v1/conversations/negotiations/{ident}/offers?page=1 returns 20 versions,
  has_more, controller epoch and any accepted agreement. Versions show created,
  expiry and active/expired/accepted/unavailable status. IDs are transport only.
- POST the same path with client_id, expected_epoch and exactly one decision_id
  or review_id, or an explicit seller_total_minor with conditions, issues an offer. Review issuance is seller-only and requires strict
  conditions_confirmed=true. Lost-ack retries preserve the original payload/UUID.
- POST /api/v1/conversations/offers/{ident}/summary revalidates current terms and
  prepares a signed five-minute buyer/offer/epoch-bound summary. It creates no
  agreement, stock hold or order. A new summary does not extend the offer deadline.
- POST /api/v1/conversations/offers/{ident}/accept requires the signed summary,
  strict confirmed=true and delivery_terms_acknowledged=true. Only the buyer can
  accept. Duplicate/concurrent acceptance returns one immutable agreement.

The shared HTTP-only cookie, Origin/CSRF, no-store and bounded conversation-body
boundary applies. No client can supply an arbitrary offer price. Current store,
conversation and negotiation locks precede catalog product/variant/unit locks.
Publication, stock, quantity/increment, pricing, policy and source scope are checked
again. Prepared summaries bind current epoch; takeover/review/control races require
a fresh summary. A valid existing offer can still be summarized while waiting for
seller review; acceptance withdraws the now-unnecessary pending request.

Offer fingerprints contain only a private hash of relevant current pricing,
product/unit/variant terms and policy. They never enter public DTOs. Shared stock
changes alone do not change the price fingerprint; availability is rechecked.
Product/price/unit/policy edits invalidate unaccepted terms. Agreement terms and
expiry remain fixed after acceptance, even if catalog prices change afterward.
SQL UPDATE is prohibited for offers and agreements. Parent retention/cleanup can
cascade; governance must be applied before any production deletion policy.

## Delivery and stock boundaries

This is a merchandise-price agreement. Delivery/pickup and any fees remain visibly
unresolved, are acknowledged explicitly, and must be confirmed before payment.
The card does not invent shipping costs or silently claim an order is placed.

Payment-secured stock is supported: acceptance reserves nothing, creates no order
and checkout/payment must recheck availability. Reservation-backed acceptance is
blocked explicitly until C-02 supplies the actual durable hold/expiry protocol.
No false successful reservation is returned. Wiring that protocol belongs with
C-02, which depends on these offer/agreement records through C-01.

Acceptance closes this negotiation selection, cancels its handback timer and leaves
the buyer/store conversation available for another selection. The agreement uses
the remaining original offer window; accepting does not start a new 24-hour timer.
Agreement expiry and offer status are computed from server time; no cleanup worker
is required for expired offers to become unusable.

## Conversation UI

Buyers request a structured offer or enter a bid, review each named product/variant/
quantity/price/condition card and explicitly check the product/terms and unresolved
fulfillment acknowledgements before accepting. Offer history has newer/older
navigation. Expired/unavailable versions cannot be accepted. Seller exception
issuance requires explicit scoped conditions confirmation. Pending price and issue
commands retain their UUID/payload for retry; clearing requires checking history.

Conversation words alone, including 'deal' and 'okay', do not call the acceptance
command. P-02 owns intent clarification and language rendering. The existing UI
still truthfully says automated bargaining replies are unavailable.

Finite offer.issue/offer.summary/offer.accept spans and attempt/duration metrics
are registered in the telemetry allowlist. No prices, summary tokens, conditions,
IDs or chat text are telemetry labels. Migration p03a710dc452b adds the records and
immutability triggers; p03b821ed563c permits explicit seller-confirmed source rows.
Downgrading the latter refuses existing direct offers rather than deleting them
to fit the older source constraint. Private audit retention,
representative race/load testing and reservation activation remain release/downstream
work; local passing scenarios are not production capacity certification.

Agreement history is participant-readable after a store closes; new commercial
actions still require an active store.

C-02 must acquire the variant write lock in the initial established lock order
for reservation-backed acceptance, rather than upgrading multiple shared locks
after reading stock. E-05 must add transactional notification events for newly
issued offers and accepted agreements; current cards use bounded polling.

## P-03 acceptance and general review

| Criterion/scenario | Evidence |
| --- | --- |
| Immutable scoped offers, own 24-hour expiry and explicit summary acceptance | test_offers.py: explicit immutable lifecycle, source pricing and expiry cases; real buyer summary browser scenario |
| Seller exceptions and clear stale/expiry UI (PP-15/16) | Direct seller source and scoped review tests; strict condition confirmation; two real seller browser paths; immutable per-version cards |
| No agreement from text (PP-17/18) | Both 'deal' and ambiguous 'okay' remain ordinary messages; explicit Review deal summary prepares only. P-02 owns automatic intent detection/clarification |
| Duplicate acceptance (PP-19) | Concurrent commands return one agreement; unique offer/negotiation constraints; no reservation on payment-secured acceptance |
| Price changes (PP-20/21) | Unaccepted price/unit/policy fingerprints revalidated; accepted prices and deadline preserved after repricing |
| Independent expiry (PP-22) | One version expires while another remains active; history remains paginated/readable |
| Stale summary (PP-32) | Epoch-bound signed token, five-minute summary expiry, source revocation, catalog/unit and stock rechecks |

Reviewed scope: source/actor authorization, exact money, lock order, immutable
commands/terms, CSRF/session boundary reuse, token audience/scope/expiry, private
projections, caller retries, concurrent acceptance, historical access, migrations,
telemetry and named UI references. Corrections include registered telemetry
operations, withdrawn pending review after acceptance, readable agreement history
after store closure, and direct explicit seller offers without fabricated consent.
No unresolved correctness finding remains in this reviewed lifecycle scope.

This acceptance covers the merchandise agreement and the safe reservation gate;
it does not activate C-02 reservations or complete checkout/payment. P-02 language
orchestration remains separate. Notifications, live verified history/comparisons,
production rollout, privacy retention and representative load/security evaluation
remain the explicitly tracked downstream/release work.

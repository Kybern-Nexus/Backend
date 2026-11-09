# P-01 acceptance and review

P-01 delivers the authoritative decision layer: deterministic policy evaluation,
validated context consumers, private audit and transactional commands. It does not
deliver model dialogue (P-02), binding offers/acceptance (P-03), or commerce records.
Consumer behavior is verified with real local context and synthetic internal
purchase/comparison producers. No live paid-history or verified-market source is
claimed. Missing integrations remain explicitly unknown and cannot grant a benefit.

## Acceptance matrix

| Criterion | Implementation | Evidence |
| --- | --- | --- |
| Contextual policy independent of language provider | Pure integer-money kernel; ordered priorities/style; current stock; exact product quantity eligibility; trusted purchase/comparison ports with unknown fallbacks; store-local ledger context | test_pricepal_engine.py; test_pricepal_context.py; test_pricepal_purchases.py; test_pricepal_purchase_service.py; test_pricepal_comparisons.py; test_pricepal_comparison_service.py |
| Intent, exceptions, privacy and purposeful concessions | Current selection/readiness/consent screening; capped private gap; seller-only exceptions; immutable idempotent commands; high-water bids; owner-only audit; controller/policy/catalog fences | test_pricepal_engine.py; test_pricepal_service.py; existing test_conversations.py and browser-session boundary checks |
| Applicable scenarios and negative/property checks | Explicit mappings below, 2000 seeded combinations of exact-money/context/priority ordering plus malformed/provenance/scope/freshness/concurrency checks | Full isolated backend execution and final source snapshot in implementation evidence |

## Scenario mapping

Paths below are relative to verification/. These mappings cover the engine portion
of each scenario. Natural-language quality, cards, notifications and downstream
commerce are verified by their owning work items, not silently counted here.

| Scenario | Executable checks | Engine result |
| --- | --- | --- |
| PP-02 above floor | test_pricepal_engine.py::test_above_minimum_is_not_automatic_acceptance | Target/context evaluated; floor alone does not accept |
| PP-03 last price | test_pricepal_engine.py::test_last_price_has_verified_reasons_and_no_final_claim | Authorized counter with finite truthful reason codes, no final-price claim; prose belongs to P-02 |
| PP-04 repeated low bid | test_pricepal_engine.py::test_repeated_low_bid_or_last_price_never_buys_concessions; test_only_meaningful_new_high_bid_earns_movement | Repetition earns no concession; movement does |
| PP-05 no review range | test_pricepal_engine.py::test_no_unconfigured_review_range_and_no_wide_gap_escalation | No invented range or below-floor authorization |
| PP-06 wide gap | same test; test_review_range_uses_exact_inequality_and_platform_cap | Counter within merchant boundary, no automatic interruption |
| PP-07 credible small gap | test_pricepal_engine.py::test_first_time_buyer_review_requires_readiness_then_explicit_wait; test_pricepal_service.py::test_automatic_review_is_consented_scoped_atomic_and_does_not_sell | Readiness then wait consent; pending seller review only, no sale |
| PP-08 first-time buyer | preceding readiness test; test_unknown_history_never_claims_new_or_loyal_customer; test_pricepal_purchases.py | Current intent can qualify without history; unknown does not imply zero |
| PP-30 private boundary | test_pricepal_service.py::test_http_only_emits_public_decision_and_rejects_another_store_principal; pure public projection/input tests | No private snapshot, target, gap, thresholds or audit in buyer output/public generation contract |
| PP-31 learned permissions | test_pricepal_engine.py::test_untrusted_fields_and_coerced_consent_are_rejected; disabled/stale/manual policy and randomized authority checks | Client/model/learned-rule fields cannot change policy or widen authority |

## Final engineering review

Reviewed the pure kernel, transactional lock order, controller/catalog fences,
immutable retry records, source contracts, public/private projections, quantity
policy persistence, migrations and scenario coverage.

Corrections made during completion:
- Trusted snapshot flags now reject coerced booleans.
- Public comparison eligibility checks explicit identity/condition/delivery basis,
  exact selection, current public availability, provenance, different store and
  freshness before any market adjustment. Unverified candidates remain observations.
- Market influence is bounded to +/-500 bps of the headroom allocation, inside the
  existing 6000-bps total cap. It cannot directly adopt a competitor's price or
  reduce the private floor. Finite market_context is the only public explanation.
- Added catalog exact-match and scoped history indexes with a reversible migration;
  this is baseline query support, not a load/capacity certification.
- Downstream source activation is tracked explicitly, avoiding a circular dependency
  between P-01 and the commerce modules that depend on it.

No unresolved correctness finding was identified in the reviewed P-01 decision
boundary after these corrections and checks. This review is not a security audit
of the entire marketplace or a production-readiness declaration.

Remaining work outside P-01:
- R-01 now wires the bounded local purchase producer described in
  `local-purchase-history.md`. Verified receipt/resolution coverage can establish
  eligibility; incomplete/legacy/truncated history stays unknown. Live partner
  acceptance, real-model review and capacity qualification remain separate.
- E-01 supplies the operator-reviewed local catalog comparison producer described
  in `reviewed-catalog-comparisons.md`. It stays unknown without eligible reviewed
  identity/condition/delivery/quantity facts; text matching remains insufficient.
  No external crawler or automatically trusted merchant claims are introduced.
- Product-detail recall, language interpretation and constrained learning belong
  to P-02; this engine cannot learn new merchant permissions.
- P-03 must revalidate selection, prices, policy, seller exceptions, expiry and stock
  before binding an offer or accepting a deal. A decision is never a reservation.
- Release work retains retention/deletion governance for private audit, runtime
  image/database rollout, source monitoring, representative load tests and real
  sales calibration. The numerical strategy is conservative engineering policy,
  not a measured conversion optimization.

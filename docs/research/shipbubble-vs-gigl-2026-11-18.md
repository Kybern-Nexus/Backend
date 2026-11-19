# Shipbubble versus direct GIGL for MartsPlaza

Reviewed 18 November 2026. Public-document review only: no account created, keys
used, paid quote requested, shipment booked or operational acceptance claimed.
At review time the owner was considering Shipbubble. On 19 November the owner
selected Shipbubble as the preferred integration; live activation remains pending.
DEC-03 remains open and MartsPlaza-provided launch delivery stays Akure-first.

## Recommendation

Prioritise Shipbubble for a sandbox evaluation as the first shipping integration
candidate. Its multi-carrier API is a better architectural fit for a marketplace
than integrating only one carrier: we can compare suitable services, book and
track through one adapter. This is an engineering assessment, not evidence that
Shipbubble is cheaper, faster or more reliable on our actual Akure lanes.

Shipbubble lists GIG Logistics among its partners. We may be able to use GIGL
through Shipbubble without a direct integration, subject to account/service
availability. Keep direct GIGL as an alternative. Aggregator availability and
carrier performance are separate: one Shipbubble API outage can affect all
carrier operations through it, and individual courier tracking quality varies.

Sources: [Shipbubble developers](https://shipbubble.com/developers),
[partners](https://shipbubble.com/partners),
[courier capability API](https://docs.shipbubble.com/api-reference/couriers/view-courier-integrations).

## Fit and implementation implications

| Need | Shipbubble public evidence | Comparison / implication |
| --- | --- | --- |
| Multiple merchants and origins | Sender/receiver address codes are inputs for rates | Supports a promising per-store-origin design; confirm marketplace account rights, billing and many merchant addresses rather than assuming subaccount isolation |
| Compare delivery choices | Rate responses include courier, service, cost and estimated pickup/delivery | More choice through one integration; no actual Akure price comparison yet |
| Pickup versus station dropoff | Rates distinguish `pickup` from `dropoff` services | Present this distinction accurately; do not call a station service doorstep pickup |
| Akure launch | No account-backed Akure origin/destination quote obtained | Direct GIGL explicitly lists Akure for doorstep delivery and has centres, but exact merchant pickup within Akure still needs validation for either route |
| National/international growth | Multi-carrier network and courier domestic/international capability fields | Account keys are tied to the shipping-origin country; international destinations do not imply one account can originate everywhere |
| Booking and labels | Label creation consumes a rate request token, courier and service | Persist the exact selection/quote and one submission claim before booking; confirm idempotency and lookup after timeout |
| Tracking and delivery events | Shipment reads, tracking URLs, signed webhooks and sandbox event simulation | Good match for existing inbox/worker architecture; a carrier status does not prove buyer acceptance, item condition or financial release |
| Returns | Return-rate endpoint exists | The documented seven-day limit creates an edge case for late-approved returns |
| Cancellation | Documented cancellation only for future scheduled shipments before processing | MartsPlaza's pre-dispatch cancellation promise is broader; confirm stop/recall, fees and actual credit timing |
| Payments | Shipping wallet and quote `total` wallet debit | Does not replace Payluk escrow or prove direct access to delivery funds held there |

Sources: [rate API](https://docs.shipbubble.com/api-reference/rates/request-shipping-rates),
[label creation](https://docs.shipbubble.com/api-reference/shipments/create-shipment),
[tracking](https://docs.shipbubble.com/api-reference/tracking/get-shipments),
[returns](https://docs.shipbubble.com/api-reference/returns/get-rates-for-a-return-shipment-request),
[cancellation](https://docs.shipbubble.com/api-reference/shipments/cancel-shipment),
[GIGL last-mile coverage](https://giglogistics.com/last-mile/),
[GIGL locations](https://giglogistics.com/contact-us/).

## Costs: what is actually established

- Shipbubble's current public pricing page advertises a ₦0/month starter offering
  and also a seven-day trial. Confirm API entitlement, account limits, paid plans
  and marketplace commercial terms rather than treating it as unlimited free API.
- Its address documentation lists 50 free validations, then ₦5 for each successful
  validation. Confirm the current account tariff; reuse accepted addresses and
  avoid needless repeat paid validation.
- Rate responses distinguish customer-facing `rate_card_amount` from wallet-debit
  `total`; connected courier accounts can have different figures. Do not silently
  turn this difference into MartsPlaza shipping profit. We have not approved a
  shipping markup or verified any saving.
- Quote input needs actual item weights (kg), package dimensions (cm), category,
  value, addresses and pickup date. Carrier remeasurement and surcharges can
  change final cost; no sample response is a real Akure tariff.
- GIGL's public FAQ advertises free BASIC enrolment and CLASS at ₦4,500/month.
  Neither establishes our negotiated API access or exact shipment cost.

Sources: [Shipbubble pricing](https://shipbubble.com/pricing),
[address validation charges](https://docs.shipbubble.com/api-reference/addresses),
[rate fields](https://docs.shipbubble.com/api-reference/rates/request-shipping-rates),
[Shipbubble terms](https://shipbubble.com/terms-and-conditions),
[GIGL merchant FAQ](https://web2.giglogistics.com/mfaq/).

## Operational and policy gaps to confirm

1. **Akure serviceability:** door-to-door pickup and delivery for actual merchant
   and buyer addresses, hours, same-day/next-day options, failed pickup/attempt
   charges and reachable support. A national network, centre or sandbox courier
   is not proof that a specific lane works live.
2. **Cash flow:** rate `total` is the shipping-wallet charge. Confirm exact debit
   point, minimum funding, balance/statement reconciliation, refund destination
   and timing, and postpaid options. Buyer delivery money in Payluk escrow cannot
   be assumed spendable before receipt. Possible approaches include a company-
   funded operating wallet or an agreed partner settlement arrangement; neither
   is an accepted direct Payluk-to-Shipbubble integration today.
3. **Returns:** return requests are documented as processable within seven days
   after shipment completion. MartsPlaza's enabled change-of-mind default is seven
   days after verified receipt, but approval and return booking may occur later;
   seller-fault protection is separate. Ask about later/partial returns, merchant
   address destinations and a normal reverse shipment where needed. Do not shorten
   buyer protection to match a courier API limitation.
4. **Cancellation:** confirm same-day processed bookings, successful stop evidence,
   non-refundable charges and wallet credits. Do not report a cancellation or
   refund merely from a successful API acknowledgement.
5. **Delivery evidence:** request available OTP/signature/photo/receiver evidence,
   timestamps, corrections and disputed-delivery handling. Signed, deduplicated
   and canonically checked carrier evidence must map to our verified-receipt
   rules; `completed` alone must not automatically release escrow.
6. **Reliability:** webhook signing is documented as HMAC-SHA512 with the API key
   in `x-ship-signature`; acknowledge within 15 seconds, with five retries at
   five-minute intervals documented. Implement durable intake, deduplication,
   replay protection and missing-event polling. A valid HMAC alone does not stop
   replay. Request exact byte/signature encoding, event identifiers/order, API
   limits and booking idempotency/recovery. Documentation examples repeat event
   names and contain malformed JSON in places; validate actual sandbox payloads.
7. **Goods/claims:** confirm sealed raw food, weight limits, packaged oil/liquids,
   valuable jewellery and any insurance exclusions, deductibles, claim deadlines
   and claim recipient. The aggregator's terms distinguish it from the carrier;
   request actual loss/damage liability and support escalation terms.
8. **Checkout compatibility:** the general terms mention Shipbubble Checkout.
   Obtain confirmation that a shipping-only marketplace API integration may keep
   Payluk as the buyer payment/escrow flow. This is a commercial clarification,
   not proof that two checkouts or replacing Payluk is required.

Sources: [webhooks](https://docs.shipbubble.com/api-reference/webhooks),
[return limits](https://docs.shipbubble.com/api-reference/returns/get-rates-for-a-return-shipment-request),
[cancellation limits](https://docs.shipbubble.com/api-reference/shipments/cancel-shipment),
[terms](https://shipbubble.com/terms-and-conditions),
[rate limiting](https://docs.shipbubble.com/get-started/rate-limiting).

The rate docs also describe processing after 18:00 WAT on the next day, pickup
scheduling at most seven days ahead and seven-day request-token expiry. Recheck
pickup date, actual service price and availability before booking; token lifetime
is not a universal guarantee of an unchanged shipping price. Respect merchant
readiness and the existing seven-day dispatch rule independently.

## Evaluation sequence

1. Register Kybern Nexus Limited, describing MartsPlaza as its marketplace product,
   at [Shipbubble signup](https://app.shipbubble.com/register). Enable API access
   and obtain sandbox credentials under API keys & Webhook. Do not post production
   keys in chat or commit credentials. Keys distinguish sandbox and production;
   API base is documented as `https://api.shipbubble.com/v1` for the integration.
2. Confirm marketplace/shipping-only terms and Akure support. Query actual courier
   capabilities and request quotes for several real Akure address pairs after
   obtaining consent to share contacts/addresses. Compare a small fashion parcel,
   5kg dry food and a heavier parcel, including VAT/insurance/extra charges.
   Sandbox quotes prove contracts, not live prices or courier coverage.
3. Exercise sandbox address/rate/label/status/cancel/return paths, the dedicated
   webhook simulator, missing/duplicate/out-of-order events and timeout recovery.
   Do not retry an ambiguous booking POST without confirmed idempotency or lookup.
4. Run separately authorised real pilot parcels in Akure, including a return or
   failed delivery, and measure actual pickup, delivery, support and reconciliation.
5. Only then select/activate the adapter. Keep sender origins, credentials, URLs,
   rate/coverage policy and merchant delivery options configurable; preserve
   Payluk and merchant-arranged delivery as separate boundaries.

[Getting started](https://docs.shipbubble.com/get-started),
[authentication](https://docs.shipbubble.com/get-started/authentication),
[sandbox webhook simulation](https://docs.shipbubble.com/api-reference/webhooks/webhook-simulator-sandbox).

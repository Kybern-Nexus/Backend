# Nigerian escrow and Akure delivery research — 2026-10-26

This is a sourced discovery shortlist, not vendor selection, reliability
certification, verified bank partnership, commercial approval or tested API
integration. No accounts were created, keys requested, messages sent or paid
services used. Public vendor statements need contract and sandbox validation.
The product owner has narrowed MartsPlaza-arranged launch delivery to Akure;
merchant delivery preferences and nationwide marketplace browsing are separate.

## Payment candidates

| Candidate | Public evidence | Fit issues before selection |
| --- | --- | --- |
| Payluk | Merchant escrow API, staging, signed events, milestones, customer wallets, partial dispute outcomes and seller-initiated bank withdrawals are documented. | Refunds are credited to a buyer wallet, not directly to bank. Published minimum withdrawal is ₦1,000, conflicting with unrestricted-amount withdrawals. Item-specific partial release while other items remain disputed is not established by a final split outcome. Default claim timers do not match our verified-handover-plus-three-day rule. |
| EscrowPay | Public API page describes bank-held conditional settlement, platform-triggered release/refund, bank transfers and sandbox access. | All buyers/sellers must verify before transacting; bank-transfer-only collection affects light buyer onboarding/payment choices. The site’s claim of unrestricted API values conflicts with its API FAQ’s ₦20,000–₦3,000,000 range. Item holds, partial bank refunds and merchant-chosen partial withdrawals are not publicly established. |
| Vesicash | Published terms describe conditional holding and partial refunds to funding source; API documentation exists. | Current homepage/docs emphasize Merchant of Record/payment orchestration. Confirm whether the escrow API product remains available for this marketplace model and get current capability/pricing/SLA terms. Older escrow articles alone are insufficient. |
| EscrowLock | Nigerian escrow service with published process and fees. | No public marketplace API/webhook contract was established in this review. Keep as an alternative to investigate, not the current integration target. |

**Suggested first technical discovery: Payluk**, because the public API exposes
more of our required lifecycle. It is not selected: wallet refunds, withdrawal
minimums, automatic release control and item-level holds must be settled first.
Keep EscrowPay as a second discussion candidate if its contract resolves the
transaction-limit and partial-settlement gaps. Vesicash requires product
availability confirmation before investing in an adapter.

Published prices are indicative and must be reconfirmed in written commercial
terms. Payluk lists 2% merchant escrow fees plus bank-withdrawal charges/VAT and
possible collection charges. This is a provider cost, independent of whether
MartsPlaza charges commission. EscrowPay publishes collection, payout and identity
verification costs; do not copy consumer pricing into the marketplace contract.
Ordinary Paystack settlement is not evidence of escrow: its terms describe
scheduled settlement. A delayed payout or split payment alone does not establish
conditional custody, item holds or dispute-controlled release.

Sources, read on 2026-10-26:

- [Payluk API](https://docs.payluk.ng/introduction)
- [Release/refund/dispute behavior](https://payluk.ng/help/release-refunds-disputes-api)
- [Seller payouts](https://www.payluk.ng/help/seller-payouts)
- [Fees](https://www.payluk.ng/help/fees)
- [Default escrow timers](https://www.payluk.ng/help/how-escrow-works)
- [Webhook delivery/reconciliation](https://payluk.ng/help/webhooks-reconciliation)
- [EscrowPay API, restrictions and commercial terms](https://api.escrowpay.app/)
- [EscrowPay consumer/API positioning](https://escrowpay.app/)
- [Vesicash current product](https://vesicash.com/), [API](https://docs.vesicash.com/), [terms](https://vesicash.com/terms/)
- [EscrowLock](https://www.escrowlock.com/)
- [Paystack settlement terms](https://paystack.com/terms)

## Akure delivery candidates

**GIG Logistics** is the first structured-integration candidate: its official
last-mile page includes Akure, its contact page lists Akure centres, and its
business pages advertise API integration. This does not verify intra-Akure
same-day service, prices, all addresses, return pickups, raw-food eligibility,
heavy rice/oil limits or signed handover evidence. Those require actual quotes
and a business/serviceability contract.

**Fluxy Pryme Logistics** is a local-pilot candidate: its own site advertises
Akure pickup/drop-off, vendor support and food/parcels, booked via WhatsApp. No
public API or machine-verifiable delivery event contract was established. Hours
are inconsistent across its pages, so confirm operations directly. A local pilot
could use an authorized operations workflow with recorded booking/reference,
actual agreed fee and verified buyer handover; a WhatsApp booking is not delivery
proof or authority to release escrow.

Sources:

- [GIGL Akure doorstep coverage](https://giglogistics.com/last-mile/)
- [GIGL Akure centres](https://giglogistics.com/contact-us/)
- [GIGL ecommerce/API services](https://web2.giglogistics.com/)
- [Fluxy Pryme services/areas](https://fluxypryme.com/)
- [Fluxy Pryme contact/operating hours](https://fluxypryme.com/contact.html)

## Evidence required before activation

Obtain named legal/custody parties and actual operating permissions; confirm
MartsPlaza’s own obligations without assuming partner custody removes them.
For payments, exercise multi-item holds, partial refunds/releases, duplicate and
late funding, amount mismatch, lost/out-of-order webhooks, reconciliation,
withdrawal failures and dispute freezes in sandbox. Verify that our three-day
clock is anchored to verified receipt and cannot be overridden by provider claim
timers. Confirm KYC, transaction minimums, chargebacks and bank-refund routing.

For Akure delivery, agree explicit origin/destination zones, weights/products,
fees, cutoffs, pickup/delivery/return handling, liability and handover evidence.
Run real trial parcels before making reliability or ETA promises. Keep provider
selection/endpoints/configuration behind adapters; no city/provider name becomes
hardcoded fulfillment authority in business logic.

## Product-owner preference and payment routing clarification

The owner prefers Payluk for escrow and GIGL for delivery, with Akure first and
potential nationwide/international expansion later. These are preferred partners
for capability/contract validation, not activated integrations. No requirements
were relaxed by this preference. Payluk discussions should address wallet versus
bank refunds, withdrawal minimums, item holds/partial release, platform-controlled
three-day receipt-based release, commission reversals and funding/settlement fees.

Recommended architecture is one buyer checkout through Payluk's supported
collection/escrow flow. Paystack is a payment gateway, but a separate direct
MartsPlaza Paystack collection is not automatically needed alongside Payluk.
If Payluk uses Paystack internally, that does not establish that our own Paystack
account or keys participate. Obtain explicit settlement/funding instructions and
authorization before implementing any bring-your-own-gateway route. Never assume
a successful direct Paystack charge proves a Payluk escrow has been funded.

Payluk documents an embedded checkout SDK and backend payment/escrow operations:
[API integration](https://payluk.ng/help/api-integration) and
[API introduction](https://docs.payluk.ng/introduction). Confirm actual supported
collection channels, processors, merchant-of-record/custody accounts and fees in
the partner contract. Keep collection and escrow boundaries configurable without
creating two independent charges or routing customer funds via an unagreed account.

## GIGL public pricing and payment follow-up

Checked official pages on 2026-10-26. No fixed intra-Akure tariff or actual
shipment quote was established. GIGL's terms say standard tariffs are available
on request. Its public calculator requests origin, destination, quantity, weight
and declared value; the initial ₦0 display is not a quote.

Published merchant plans: BASIC has free enrolment and 2.5% shipping discount;
CLASS costs ₦4,500/month with 20% shipping discount. Both advertise doorstep
benefits; CLASS also advertises shipment returns and interstate bulk pickup.
“Free doorstep delivery” does not establish zero shipping cost; confirm the
applicable service and exclusions. CLASS payments use a funded GIGGo/merchant
wallet; no over-the-counter payments. API debit timing and any invoice/credit
facility remain unconfirmed.

Sources: [merchant plans/payment](https://giglogistics.com/e-commerce/),
[FAQ](https://giglogistics.com/mfaq/),
[calculator](https://giglogistics.com/shipping-price-calculator/),
[GIGGo](https://giglogistics.com/giggo/), [terms](https://giglogistics.com/terms/).

The pickup-city list on GIGGo omits Akure, although GIGL lists Akure centres and
last-mile destination coverage. Its general FAQ lists same-day delivery in Lagos,
Port Harcourt and Abuja. Neither list establishes intra-Akure merchant pickup or
same-day availability. Confirm the required local service before integration.

Terms exclude loading/offloading and specialised protective packaging from the
shipping fee; packaged weight can change the charge. Storage fees can apply to
unclaimed shipments. CLASS return benefits must be reconciled with general
shipper-paid return terms in the actual service contract.

Cash-flow implication (engineering inference): a prepaid carrier wallet may need
MartsPlaza operating funds before buyer escrow is released. Do not assume escrow
funds can be withdrawn early to finance shipping. Agree delivery-charge custody,
early release if permitted, reimbursement and cancellations with both providers.
No exact ₦1,000 Akure rate, carrier markup, subscription purchase or change to
customer billing was approved by this public-pricing research.

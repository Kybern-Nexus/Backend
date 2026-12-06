# MartsPlaza product specification

Version: 0.5.0  
Status: Product baseline approved by the product owner; not an implementation claim  
Date: 2026-10-19  
Scope: First release, future scope, cross-product relationships, and open decisions

Owner amendment, 26 November 2026: the
[Payluk meeting/policy record](../commerce/payluk-meeting-confirmations-2026-11-26.md)
and [launch policy](launch-commercial-policy.md) govern the adopted seller-requested
24-hour response process and retained collected commission with seller-funded
seller-fault refunds. Revised runtime implementation is tracked separately.

Approval recorded: 2026-10-19. Approval establishes the requirements baseline;
explicitly open decisions and external dependencies remain unresolved.

Commercial clarification (8 November 2026): the later owner-approved
[launch commercial policy](launch-commercial-policy.md) supersedes the original
revenue proposals below. Provider charges, taxes and capability acceptance remain
external dependencies.

Merchant verification amendment (24 November 2026): the owner reported Payluk's
confirmation that merchant-customer transactions require bank-account resolution,
with no additional KYC supplied or required by Payluk. The owner approved the
[launch merchant verification policy](merchant-verification-launch-policy.md).
It supersedes the original blanket KYC withdrawal gate; business/CAC verification
is later scope, and bank confirmation never earns an identity/business badge.

This document records the implementation baseline established with the product
owner. Foundation work may proceed under the linked implementation plan; the
existing repositories do not yet satisfy the full baseline. Items labelled
**proposed**, **open**, or **dependency** are not settled product behaviour or
confirmed external capabilities. Implementation readiness is not launch approval.

The [Marts specification v0.1.0](../pricepal/specification-v0.1.0.md) remains the
detailed companion for bargaining. This document adds the wider marketplace,
merchant, fulfilment, financial, discovery, and support context. Later requirements
are consolidated here without silently rewriting the earlier version.

## 1. Vision and audience

MartsPlaza is a seller-centric marketplace that brings familiar market trading
online: merchants own their storefronts, display products, manage inventory, build
customer relationships, and let customers bargain naturally.

The founding promise is: **a merchant's store can keep selling when the merchant
is away from their device, within the merchant's instructions**. A seller going
offline should not unnecessarily lose a ready customer.

The initial audience is merchants already selling through WhatsApp, Instagram,
and similar channels. Those channels can remain marketing channels; shopping,
negotiation, orders, and payment happen through MartsPlaza. Physical market traders
remain a longer-term audience.

Reachable initial categories include fashion/accessories (clothes, shoes,
jewellery) and raw food staples (rice, beans, garri, cooking oil). The marketplace
is not restricted to these categories. Prepared-meal ordering is not part of the
established food scope.

## 2. First-release requirements

### 2.1 Merchant ownership, identity, and presence

| ID | Requirement |
| --- | --- |
| MER-01 | One store per merchant for launch. Only the owner manages it; no staff accounts. |
| MER-02 | Merchants can set up a store, list and sell without document-based identity or business/CAC verification at launch. Merchant-provided personal/legal name, verified email, contact phone and account security controls still apply. |
| MER-03 | Launch Payluk withdrawals require a current resolved and merchant-confirmed bank account under the explicit bank-resolution eligibility policy, eligible available proceeds and consent to actual fees. Identity documents and CAC verification are not blanket requirements. Risk/revocation and financial-review holds remain effective. |
| MER-04 | Bank confirmation grants no identity or verified-business badge. Business/CAC verification is deferred until after initial launch; any later identity/business/location verification must have its own evidence and clearly named status. |
| MER-05 | Store identity includes name, logo, description, public link, relevant contact details, opening hours, and physical address where applicable. |
| MER-06 | Buyers can distinguish merchant availability, Marts availability, and physical-store opening hours. Physical closure or an away merchant does not automatically stop authorized online selling. |

Owner-reported Payluk clarification (24 November 2026): bank resolution is its
merchant-customer verification requirement. MartsPlaza may perform risk-based
checks separately; this does not imply Payluk provides identity verification.

### 2.2 Public storefront and marketplace boundaries

| ID | Requirement |
| --- | --- |
| STO-01 | Every store has a public shareable address. Customers can browse without an account. Clicking its name or logo opens its storefront. |
| STO-02 | A storefront behaves like that merchant's own e-commerce shop: all products, categories, search results, filters, and recommendations belong to it. |
| STO-03 | Store product pages and conversations retain their store context. No competing-store products or advertisements appear in the storefront. |
| STO-04 | A clearly labelled action such as “Explore MartsPlaza” returns to marketplace-wide discovery. Store search never silently expands to other stores. |
| STO-05 | Empty store results can explicitly offer a separate marketplace-wide search. |

Featured products, new arrivals, offers, reviews, and store information can be
organized within the storefront, but must remain merchant-exclusive.

### 2.3 Customer entry and continuity

| ID | Requirement |
| --- | --- |
| BUY-01 | Guests can browse, negotiate, and build a cart. Lightweight registration or an available social login enables order placement. |
| BUY-02 | Guest conversations, offers, and cart contents carry into the authenticated relationship rather than being lost at registration. |
| BUY-03 | Delivery requires the necessary delivery address and contact information. Physical-store pickup does not require a delivery address. |
| BUY-04 | One ongoing buyer–store conversation contains separate negotiation sessions and linked purchases. Completing a purchase does not close the relationship. |

Exact lightweight verification methods and supported social providers remain
open. The previous purchase and negotiation history is private to its store.

### 2.4 Catalog, units, variants, and inventory

| ID | Requirement |
| --- | --- |
| CAT-01 | Products support category-appropriate information: for example size/colour for clothing, size for shoes, and grade, variety, weight, volume, or packaging for staples. |
| CAT-02 | Each variant has its own stock and can have its own asking price and private minimum. A product-wide minimum is the default when the variant does not override it. |
| CAT-03 | Negotiable products require a positive effective private minimum no higher than the applicable asking price before publication. Non-negotiable products do not require a minimum. |
| CAT-04 | Raw food buyers can request custom quantities. Merchants define units, price basis, minimum quantities, and allowed increments. |
| CAT-05 | Merchants can define measures such as cups or paint buckets and explain their size. Shared inventory requires a merchant-supplied conversion to the base stock unit; Marts must not guess equivalence. |
| CAT-06 | No preorders or made-to-order sales for launch. Purchases require available inventory for the selected variant and quantity. |
| CAT-07 | Merchants can record external sales, restocking, damage/loss, and corrections, with reasons and stock history. External sales reduce stock without a MartsPlaza payment or commission. |
| CAT-08 | Checkout validates current inventory before payment secures it. Known unavailable items are excluded from a payable order. |

Stock measurements must support the agreed increments rather than assume all
quantities are whole items. Rounding and conversion precision require design.

### 2.5 Marts and merchant authority

| ID | Requirement |
| --- | --- |
| NEG-01 | Combine conversation with structured offers. The conversation layer interprets and explains; the decision engine alone authorizes prices, concessions, agreements, and state changes. |
| NEG-02 | Bargaining is contextual and natural. An offer meeting the minimum is not automatically accepted. Repeated low bids do not automatically earn concessions. |
| NEG-03 | Merchants combine selling preferences and priorities. Learning adapts within authority; changing permissions requires approval. Every configurable setting has a visible default unless it is a required merchant fact such as the minimum. |
| NEG-04 | Relevant context can include verified product facts, inventory/scarcity, store sales, comparable public prices, quantity, new/regular customer status, and this store's purchase and negotiation history. |
| NEG-05 | Marts can use buyer–merchant conversations within that store for continuity. It has no access to private dealings in other stores. Public response generation must not expose private pricing boundaries. |
| NEG-06 | Only the seller can approve below-minimum exceptions. Automatic escalation requires a configured small-gap range, credible buying intent, and buyer consent to wait. A wide gap is declined without automatic seller interruption. |
| NEG-07 | Buyers can request the merchant. Merchants can require involvement in every sale. Seller takeover pauses Marts; authorized resumption defaults to 10 minutes of seller inactivity unless manual control is retained. |
| NEG-08 | Explicit seller exceptions apply only to their stated buyer, product, quantity, and conditions; they do not change the general minimum. Ambiguous seller statements require clarification/confirmation. |
| NEG-09 | Clear acceptance intent presents a summary; ambiguity prompts clarification first. Only explicit acceptance of the authoritative summary records an agreement. |
| NEG-10 | Each offer has a 24-hour validity window. Applicable changes invalidate unaccepted offers; accepted agreements keep their disclosed terms until expiry, subject to stock policy. |

Full behaviours and scenarios are in the companion specification. Relevant private
conversation context is distinct from publicly generated explanations: encryption
in transit and at rest must support authorized assistant access, and this must
not be misrepresented as exclusive buyer–seller end-to-end encryption.

### 2.6 Cart, agreements, checkout, and stock

| ID | Requirement |
| --- | --- |
| ORD-01 | A marketplace-wide cart groups items by store. Checkout and payment are per store for the first release; other stores' items remain in the cart. |
| ORD-02 | Each store checkout can contain multiple products and applicable negotiated agreements. Variant, quantity, terms, expiry, and availability must remain consistent through payment. |
| ORD-03 | Default: payment secures stock. Agreement alone does not reserve it; buyers see that availability can change. |
| ORD-04 | Optional merchant policy: acceptance reserves the agreed quantity for 30 minutes by default, with configurable duration and automatic release of unpaid reservations. |
| ORD-05 | Price validity and reservation validity have separate clocks. Reservation expiry can release inventory while the agreed price remains valid, subject to availability. |
| ORD-06 | Prevent overselling during competing payments/reservations. Payment confirmation, expiry, and inventory races need an explicit provider-compatible design. |
| ORD-07 | If an unexpected fulfilment issue is discovered after purchase, notify the buyer and allow cancellation/refund for affected items. Never substitute without explicit consent. Advanced split-fulfilment tooling is not a launch requirement. |

### 2.7 Delivery and pickup

| ID | Requirement |
| --- | --- |
| FUL-01 | Stores can offer delivery and physical-store pickup. Pickup requires a physical store location for launch; ad hoc meeting places/collection points are later scope. |
| FUL-02 | Launch with MartsPlaza-connected delivery via Shipbubble and eligible physical-store pickup. Merchant-arranged delivery is deferred. Target nationwide Nigerian serviceability, validated against actual route/package quotes; do not restrict launch configuration to Ondo/Akure by default. Merchants confirm collection contacts and reusable measured packing profiles. Products may be published without profiles, but courier checkout requires packing coverage for the selected quantities. |
| FUL-03 | Buyers choose delivery or eligible pickup. The backend selects suitable courier service(s) and quotes every automatically calculated parcel; show merchandise, delivery and total separately, without a courier list or separate acceptance prompt. Bind quotes to actual quantities, prices, profiles and addresses. After payment the delivery fee is fixed: MartsPlaza investigates provider changes internally without surcharging the buyer. Never invent weights, dimensions, categories, contacts or delivery promises. |
| FUL-04 | A paid order must be dispatched or prepared for pickup within its promised timeframe, never more than seven days after payment. Shorter disclosed promises still apply. |
| FUL-05 | A missed merchant deadline lets the buyer cancel for refund or explicitly agree to a revised date. No silent extension. |
| FUL-06 | Buyers have seven days to collect, starting when the order is ready and they have been notified. Reminders and the collection deadline are visible. |
| FUL-07 | After pickup expiry, the seller can cancel the uncollected order or agree an extension with the buyer. Cancellation refunds held payment and restores eligible stock; no collection means no fund release. |
| FUL-08 | Launch tracking is an order timeline: preparing, dispatched, delivered/collected, with provider updates where available. Courier bookings retain per-parcel tracking and remain separate from verified buyer handover. Merchant-managed delivery is deferred. Live maps are later scope. |

MartsPlaza delivery must not be displayed as a guaranteed quote or ETA for an
unsupported address, weight, product, or route. Provider coverage and exception
handling are external dependencies.

### 2.8 Verified handover and release of proceeds

| ID | Requirement |
| --- | --- |
| PAY-01 | Buyer payment remains held by the financial partner until release conditions are satisfied. Seller sees pending proceeds separately from available proceeds. |
| PAY-02 | Store pickup uses a buyer-held handover code. Pending Shipbubble OTP/POD confirmation, canonical courier-delivered evidence for all paid parcels enables buyer receipt confirmation or dispute and a buyer notification; it is not code-verified handover, buyer receipt or release authority. Seller-initiated Payluk notice starts its 24-hour response period only after provider confirmation, never from delivery alone. See [delivery review policy](../commerce/carrier-delivery-receipt-policy.md). |
| PAY-03 | Explicit buyer receipt confirmation releases applicable undisputed proceeds. Otherwise a seller requests release for a delivered order; Payluk notifies the buyer and applies its 24-hour no-confirmation/no-dispute process. No unconditional local release solely from a delivery timestamp. |
| PAY-04 | Expected arrival alone, seller-marked delivery alone, or pickup readiness alone cannot start the release clock. |
| PAY-05 | Holds, release, disputes, and refunds operate at item/quantity level. Unaffected items follow their normal release schedule. |
| PAY-06 | MartsPlaza must not itself custody customer money. A suitable licensed financial partner holds and disburses funds; the displayed balances are accounting records of proceeds. |
| PAY-07 | Seller-initiated payouts can be any amount up to available proceeds, subject to provider limits and fees. Pending/disputed funds cannot be withdrawn. Current provider-specific eligibility is required; launch Payluk eligibility is resolved and confirmed bank details, without a separate identity/CAC document gate. |
| PAY-08 | Track pending proceeds, available proceeds, and payout processing separately. Payment, financial release, and bank payout are distinct events. |

This is an intended partner-held model, not a conclusion that MartsPlaza is exempt
from regulatory obligations. Provider contracts, control of funds, permitted
holding periods, KYC, refunds, payout mechanics, and Nigerian legal/regulatory
requirements need validation before launch. The existing gateway integration is
not evidence of support for the full model.

### 2.9 Disputes, returns, refunds, and support

| ID | Requirement |
| --- | --- |
| DSP-01 | Buyer reports a problem from the order, selects affected items/quantities, gives a reason, and can attach evidence. A formal dispute appears as a linked card in the ongoing store conversation, with a focused dispute discussion. |
| DSP-02 | Missing/non-received, incorrect, damaged/defective, and materially misrepresented goods are covered. The formal dispute immediately holds the affected funds. Ordinary chat is not itself the authoritative financial state. |
| DSP-03 | Buyer and seller can resolve the issue within MartsPlaza. Explicit resolution actions record any agreement; casual wording cannot silently close the case or move funds. |
| DSP-04 | Either party may request platform support immediately. Unresolved disputes escalate automatically after 48 hours, without automatically deciding release/refund. |
| DSP-05 | Human MartsPlaza support decides escalated cases using relevant evidence and context. Marts may summarize but cannot decide who receives disputed funds. |
| DSP-06 | Support decisions have a 48-hour review window before disputed funds move. Either party can submit new evidence; an accepted review keeps affected funds held until resolved. |
| DSP-07 | Merchant policy controls change-of-mind returns, including eligibility, window, condition requirements, and return costs, disclosed before purchase. This is separate from remedies for problematic goods. |
| DSP-08 | For a return-required refund, funds remain held until seller receipt confirmation. Verified return delivery starts a three-day seller confirmation/report-a-problem window; silence triggers the agreed refund automatically. A reported issue keeps funds held for resolution. |
| DSP-09 | Explicit seller/platform approval can authorize a refund without return. |
| DSP-10 | Buyers do not pay return delivery for incorrect, defective, damaged, or materially misrepresented goods; case responsibility is assigned to seller/provider. Change-of-mind costs follow the disclosed merchant policy. |
| DSP-11 | Refunds credit the buyer’s MartsPlaza wallet held by the financial partner; disclose this before purchase and in the refund flow. Bank details are collected securely only for a separately requested withdrawal, with account-name verification and explicit confirmation. Never collect them in dispute chat. |
| DSP-12 | Confirm actual provider wallet credit before settling the approved refund entitlement; display any shortfall as pending. Buyer-initiated bank withdrawals require at least ₦1,000 bank net plus the dynamically quoted buyer-paid fee, available confirmed balance, verified bank details and explicit quote consent. Wallet credit is distinct from bank payment, and neither bypasses return or review conditions. |

One dispute can cover several items, but must preserve separate affected amounts
and quantities. Discounts, delivery charges, commissions, payment fees, and rounding
follow the approved allocation/refund rules and immutable paid terms; a case outcome alone does not execute settlement.

### 2.10 Cancellations

| ID | Requirement |
| --- | --- |
| CAN-01 | Unpaid orders can be cancelled; applicable reservations are released. |
| CAN-02 | Before dispatch, buyers can select affected items and a reason, then choose “Cancel now” or “Let the seller respond.” Seller awareness is not seller veto power. |
| CAN-03 | Notify the seller and pause dispatch of affected items. Seller may seek context or propose a revised deal; only explicit buyer acceptance changes the deal. First-release revisions reduce prices for the original paid item lines and quantities; replacements, quantity changes and delivery changes come later. An accepted price reduction records the refund difference due, not confirmation that a refund was sent. |
| CAN-04 | A buyer choosing to wait can cancel sooner. If no revised deal is accepted within 24 hours, cancellation proceeds. A seller's response alone does not restart the clock. |
| CAN-05 | Already-dispatched items require delivery-stop/return handling as applicable; exact post-dispatch cancellation and charge rules remain open. |

For paid cancellations, use the agreed held-fund/refund process. The boundary
between dispatch and cancellation must be enforced consistently, not decided by
which screen a participant happens to be using.

### 2.11 Feed, search, engagement, and reviews

| ID | Requirement |
| --- | --- |
| DIS-01 | Homepage is a scrollable product feed from multiple stores, with search, filters, photos, optional short videos, store identity, price, negotiability, and shopping actions. Separate promotional posts are later scope. |
| DIS-02 | Buyers control preferences and location filtering. They can select a location or use current location for nearby discovery, while retaining nationwide browsing. Do not silently make all discovery local. |
| DIS-03 | Interest selection at onboarding is optional. Start with a general feed if skipped; personalize over time from chosen interests, likes, saves, and browsing, with adjustment/reset controls. |
| DIS-04 | Products have publicly counted likes. Saved-for-later lists are private; neither action reserves stock or preserves a price. Following stores is out of scope. |
| DIS-05 | Store-private conversations and negotiation histories are excluded from cross-store feed personalization and advertising. |
| REV-01 | Verified buyers can review products and stores separately, with star ratings, written feedback, and optional photos. Likes are not verified reviews. |
| REV-02 | Encourage contacting the merchant or reporting a problem before posting a negative review, without blocking honest feedback or requiring positive feedback as a resolution condition. |
| REV-03 | Merchant replies and buyer follow-up comments form a visible thread. Buyers do not replace the original rating/text through the normal review flow. Moderation for abuse or exposed personal information is separate. |

Confirmed 2026-10-30: verified delivery or pickup unlocks review eligibility,
including while a dispute is open. Encourage attempted resolution without making
it a prerequisite or conditioning refunds on positive feedback.

Confirmed 2026-10-30: authorized support may hide/restore reviews or comments for
exposed personal information, spam, threats or abuse, with an immutable audit
trail. Honest negative feedback and open disputes are never moderation grounds.
Reports do not automatically hide content; original feedback remains preserved.

### 2.12 Notifications

| ID | Requirement |
| --- | --- |
| NTF-01 | In-app, push, and email are first-release channels, not later enhancements. WhatsApp is provisional future scope. |
| NTF-02 | Buyers and merchants choose channels. Notifications link to the relevant conversation, offer, review request, order, dispute, or payout state. |
| NTF-03 | Provide applicable offer/reservation, seller-review, fulfilment, collection, fund-release, return, and support-review reminders. Notification failure does not extend a deadline or falsely report a committed action. |
| NTF-04 | Merchant-private pricing and customer bank details must not leak through buyer messages, shared notification payloads, or public views. |

Exact notification triggers, reminder offsets, mandatory service notices, consent,
push opt-in, retry/fallback, and deduplication policies require design.

### 2.13 Frontend delivery and discoverability

| ID | Requirement |
| --- | --- |
| WEB-01 | Optimize product/store images for display size and device, with responsive delivery, modern formats where supported, stable dimensions, and selective lazy loading. |
| WEB-02 | Use CDN delivery/caching where appropriate for public media, static assets, and eligible public content; do not share-cache private or personalized transactional data. |
| WEB-03 | Public store/product/category discovery supports SEO with server-rendered content, crawlable navigation, correct metadata/canonicals, sitemaps, and accurate structured data. |
| WEB-04 | Apply frontend performance budgets, measure real user experience, and avoid shipping unnecessary client code or loading all feed media upfront. |
| WEB-05 | CDN/search projections never authorize a price, agreement, payment, or stock allocation; checkout revalidates current authoritative state. |

See [frontend performance and SEO](../frontend/performance-seo-v0.1.0.md).
Supporting infrastructure direction is in [architecture v0.5.0](../architecture/design-v0.5.0.md):
RabbitMQ/Celery durable processing, Redis ephemeral pub/sub/cache, a dedicated
Elasticsearch engine, and PostgreSQL/JSONB as the authoritative
application data store. Provider choice, SLOs, and availability topology remain open.

### 2.14 Observability and portable integrations

| ID | Requirement |
| --- | --- |
| OBS-01 | Instrument end-to-end application traces, structured logs, metrics, safe user events, and distinct durable audit records from the start. |
| OBS-02 | Trace HTTP, database/search, outbox/RabbitMQ/Celery, and provider operations with correlation across retries and long-lived workflows. |
| OBS-03 | Monitor response latency/errors/saturation, queue age/retries/dead letters, worker health, indexing lag, Marts latency/cost, and frontend experience. |
| OBS-04 | Monitor item allocations, deadline lag, holds, refunds/payouts, and reconciliation without treating telemetry as the financial source of truth. |
| OBS-05 | Capture user/product events with approved, store-private boundaries; exclude raw secrets, chats, banking details, and private minimums by default. |
| OBS-06 | Define dashboards, actionable alerts, routing owners, runbooks, and recovery checks alongside each workflow; numerical SLOs remain proposals pending validation. |
| OBS-07 | Use OpenTelemetry/Collector with configurable production exports; development Compose includes Prometheus, Loki, Tempo, Grafana and selected alert routing. |
| OBS-08 | Bound telemetry overhead, buffers, cardinality, sampling and retention. Diagnostic outages must not block shopping or erase durable audits/business obligations. |
| CFG-01 | Configure infrastructure endpoints, secrets, TLS, regions, queues/indexes/buckets, limits, timeouts and retries through validated settings, not business code. |
| CFG-02 | Isolate provider-specific SDKs/contracts in adapters. Compatible rehosting is configuration-only; incompatible APIs may need an adapter without rewriting business policy. |
| CFG-03 | Validate required provider capabilities explicitly; do not imply providers are interchangeable or silently weaken financial/authority semantics. |

See [observability contract v0.1.0](../observability/contract-v0.1.0.md) for the
workflow matrix, event/privacy rules, proposed targets, and verification scenarios.
Instrumentation is an implementation requirement, not a claim of existing coverage.

### 2.15 Testing, security, and operational readiness

| ID | Requirement |
| --- | --- |
| TST-01 | Tests accompany implementation: domain, real-service integration, frontend/browser, provider-contract and relevant security/regression checks. |
| TST-02 | Verify concurrency, idempotency, rollback and financial/stock invariants under duplicates, out-of-order events, crashes and uncertain provider outcomes. |
| TST-03 | Use isolated synthetic test data/environments and controlled clocks; ordinary tests cannot target production or trigger real transfers/customer messages. |
| TST-04 | Measure representative performance, sustained load, backpressure and dependency-outage/recovery behaviour; successful builds alone are insufficient. |
| SEC-01 | Threat-model the platform and map applicable controls to a selected OWASP ASVS release/scope; record testable authorization/privacy boundaries. |
| SEC-02 | Secure identity/recovery, privileged access, inputs/uploads, sessions, APIs/webhooks, secrets and Marts; maintain safe public/private response and telemetry contracts. |
| SEC-03 | Include dependency/container/secret/static and appropriate dynamic checks; independently assess the application before broad real-fund launch and retest consequential fixes. |
| SEC-04 | No unresolved critical findings at launch; high findings require remediation or accountable time-bound risk acceptance with mitigation. |
| OPS-01 | Demonstrate backup restoration, reconciliation, migration compatibility and safe rollout/rollback; assign formal recovery objectives. |
| OPS-02 | Launch with actionable alerts, runbooks, named responders, incident procedures and safe audited emergency controls. |
| OPS-03 | Validate actual financial/delivery arrangements, support capacity, customer policies, privacy obligations, accessibility/mobile behaviour and notification/domain readiness. |
| OPS-04 | Maintain release evidence linked to requirements, artifact/revision, environment, execution result, owner and reviewed residual risks; documentation alone does not pass a gate. |

The [readiness contract](../readiness/contract-v0.2.0.md) defines INV-01–INV-12
and launch gates G-01–G-08. The [implementation plan](../implementation/plan-v0.2.0.md)
sets dependency order and starts with foundation tasks F-01–F-06. Numerical SLOs,
legal/financial capabilities and unassigned owners remain explicit open work.

### 2.16 Secure browser authentication

| ID | Requirement |
| --- | --- |
| AUTH-01 | Browser authentication uses HTTP-only cookies, not access/refresh JWTs managed in localStorage/sessionStorage. |
| AUTH-02 | Production cookies require Secure, appropriate SameSite, host/path scoping, expiry and server-side validation/revocation; insecure development settings cannot apply in production. |
| AUTH-03 | Cookie-authenticated mutations require explicit CSRF protection and reviewed exact-origin/CORS handling; HTTP-only alone is insufficient. |
| AUTH-04 | Login, guest linking, OAuth, logout, recovery, suspension and privilege changes enforce session rotation/revocation and participant/store authorization. |
| AUTH-05 | Authentication secrets must not appear in browser-readable responses/URLs, public caches, analytics, logs or model inputs. |
| AUTH-06 | Browser, SSR and realtime access are verified under the cookie contract; stale bearer-token compatibility has an explicit migration cutoff. |

See [secure browser authentication](../security/browser-auth-v0.2.0.md). Access and refresh tokens in HTTP-only cookies with PostgreSQL-backed
rotation/revocation are agreed; exact lifetime/topology and rotation
mechanics remain detailed design choices rather than invented defaults.

## 3. Financial and deadline examples

### Item-level hold

An order contains goods totalling ₦30,000. A dispute concerns one ₦8,000 item.
That item's applicable amount remains held; the other ₦22,000 follows normal
release rules. If the resolution is a refund, it concerns the disputed item rather
than the entire order. This illustration excludes delivery/fee allocation, which
is still open. A dispute over one unit of several must identify that quantity.

### Separate clocks

| Clock | Default / maximum | Starts from | Does not imply |
| --- | --- | --- | --- |
| Offer validity | 24 hours per offer | Offer issuance | Reservation or payment |
| Optional stock reservation | 30 minutes, configurable | Explicit accepted agreement under reservation policy | Permanent stock ownership |
| Seller inactivity handback | 10 minutes, configurable | Seller inactivity; precise event semantics proposed in Marts spec | Approval of an exception |
| Pre-dispatch retention discussion | 24 hours | Buyer's explicit choice to let seller respond | Seller permission to block cancellation |
| Dispatch / ready for pickup | Promised timeframe, maximum seven days | Paid order | Verified buyer receipt |
| Pickup collection | Seven days | Ready status plus buyer notification | Fund release |
| Buyer response to Payluk release request | 24 hours | Payluk buyer notification after seller request for a delivered order | Release solely from delivery, assumed notice or an unresolved dispute |
| Seller return confirmation | Three days, platform-configured | Verified return delivery | Automatic rejection of buyer's return |
| Unresolved dispute escalation | 48 hours | Formal dispute opening | An automatic financial decision |
| Support-decision review | 48 hours | Decision publication/notice; exact notice semantics open | Immediate movement of disputed funds |

An expected delivery date cannot substitute for verified handover. A return and
the original delivery have distinct confirmation windows.

## 4. Product relationships and end-to-end journey

| Connection | What must remain consistent |
| --- | --- |
| Social channel → storefront | Shared link opens the merchant's exclusive public shop. |
| Marketplace → storefront | Store click changes search/filter scope explicitly; exit returns to marketplace. |
| Product → Marts | Selected variant, unit, quantity, verified facts, available stock, private effective minimum, and merchant authority. |
| Guest → registered buyer | Cart, conversation, active offers, and store relationship persist safely. |
| Conversation → negotiation | Ongoing relationship contains distinct negotiations; messages do not themselves override recorded authority. |
| Negotiation → summary → agreement | Authorized offer version, quantity, conditions, expiry, buyer acceptance, and applicable stock policy. |
| Shared cart → checkout | One merchant per payment/order for launch; negotiated and fixed-price items stay properly priced. |
| Checkout → fulfilment | Valid stock, paid amount allocation, chosen service/pickup, costs, promised times, and contact/address details. |
| Handover → release | Buyer-held proof starts the correct item/order confirmation window, not an unverified seller update. |
| Dispute → ledger | Affected item quantities are held; unaffected amounts can progress. No payout or refund consumes the same funds twice. |
| Return → refund | Agreed return conditions, verified return, seller response window, review holds, and verified credit to the buyer’s provider-held wallet. |
| Released proceeds → payout | Only available, undisputed proceeds and an eligible verified merchant can enter a partner-processed bank payout. |
| Purchase → review / repeat visit | Verified review eligibility, immutable original review with follow-ups, and store-private customer context. |

Normal purchase path:

1. Discover an item in the feed or enter a shared storefront.
2. Select variant/quantity; buy at listed terms or negotiate through Marts.
3. Confirm an authorized summary when negotiating; apply the stock policy.
4. Register lightly or use social login if needed, preserving guest context.
5. Check out one store, select fulfilment, validate stock/terms, and pay the partner.
6. Merchant fulfils within the disclosed deadline; buyer-held code verifies handover.
7. Buyer confirms, or the seller-requested Payluk notification/24-hour process completes without dispute; eligible
   item proceeds become available.
8. Verified seller requests any eligible payout amount from the financial partner.
9. Buyer reviews the experience and can return to the same store conversation.

Exception paths include seller-review requests, stale/expired offers, lost stock,
payment failures, missed deadlines, cancellation, item disputes, returns, support
review, and payout failures. They must preserve the same authoritative records.

## 5. Merchant and platform workspaces

Merchant workspace priorities are: decisions needed, paid orders to fulfil,
Marts activity/deals while away, stock health, sales, and proceeds/payout status.
Owner-only access applies for launch.

Platform operations need human support case handling, evidence access, scoped
financial resolution actions, review requests, merchant identity status, and review
moderation. **Proposed:** a dedicated internal administrative workspace with audit
records and role-restricted actions. Detailed staff roles and workflows are not
yet agreed; ownership of human support cannot be deferred merely because its UI
is unfinished.

## 6. Launch revenue policy and remaining partner fees

The product owner identified display advertising, sponsored products/stores, and
paid promotions as revenue opportunities. Display placements should be quiet and
non-interruptive, not pop-ups. Sponsorship must be labelled; it must not influence
Marts's decisions, use cross-store private chats, or appear as competitor
placements inside a merchant's storefront.

The approved launch commission is **5% of each item's agreed price before
promotional discounts**, excluding delivery. Negotiated prices form the agreed
base. Eligible waitlist merchants receive a one-time 30-day commission waiver
from their first qualifying store activation. Commission reverses proportionally for protected refunds and uncollected voluntary-return commission; already-collected commission is retained on voluntary refunds under the 18 November amendment. Actual provider charges are disclosed separately; the
confirmed fee, shipping, refund and waiver rules are in the
[launch commercial policy](launch-commercial-policy.md). Provider/tax acceptance
still gates billing activation; illustrative charges are not actual fee quotes.

Subscriptions, paid promotion formats/prices, ad-launch timing, and paid store
verification remain to be decided. Advertising revenue cannot be assumed before
there is useful shopper traffic. Merchant price floors and net margins after fees
must be distinguished in financial disclosures.

## 7. Explicit later / excluded scope

| Capability | Scope decision |
| --- | --- |
| Multiple stores per merchant | Later; one for launch |
| Store staff accounts | Later; owner-only for launch |
| Combined multi-store checkout/payment | Later; retain shared cart but pay per store |
| Preorders / made-to-order | Excluded from first release |
| Ad hoc pickup meeting points | Later; physical-store pickup only at launch |
| Live delivery maps | Later; order timeline first |
| WhatsApp notifications | Optional future channel |
| Business registration verification | Later, distinct from identity KYC |
| Store location verification / directions | Later; a displayed address is not proof of verified location |
| Paid store verification | Potential future income; paying funds checks and never guarantees approval/badge |
| Standalone promotional posts | Later; product-based feed first |
| Following stores | Not needed in agreed scope |
| Advanced partial/split fulfilment | Not required for launch; keep an item-level exception/refund path |

Personalized product discovery, optional short product videos, push notifications,
item-level financial holds, and returns/support handling are part of the established
launch scope; they are not silently deferred in this document.

## 8. Unresolved dependencies and decisions

### Financial partner and launch feasibility

- Identify a licensed partner supporting actual custody/holding, item-level
  allocations, delayed/partial release, disputes, refund-to-wallet, separately confirmed bank withdrawals, arbitrary eligible
  payout amounts, and required KYC. Confirm whether all are supported in one model.
- Validate Nigerian legal/regulatory obligations and provider contractual rules.
- Confirm the confirmed bank-only launch requirement, remaining provider evidence, supported banks,
  beneficiary checks, payout minimums, fees, failures, and reconciliation.
- Define fee/discount/delivery allocation, fund ownership after each event, refunds
  after prior release, payment reversals/chargebacks, failed refunds, and how late
  accepted review evidence relates to already completed transfers.
- Resolve the full support appeal/review process, including what happens after
  the reviewed decision, rejected review requests, and whether further reviews
  exist. The agreed 48-hour window does not imply endless review cycles.

### Delivery and inventory

- Akure launch provider availability and exact service zones, food/weight restrictions, quotes/quote expiry,
  merchant-delivery configuration, and liability when delivery fails.
- Secure code issuance, validation, fallback evidence, and buyer/seller claims
  about false handover. A single code's relation to multiple items requires design.
- Verified return delivery proof and its equivalent handover mechanism.
- Race-safe payment/stock behaviour, reservation limits, conversions/rounding,
  inventory corrections that affect reserved stock, and post-dispatch cancellation.
- Treatment of perishable/hygiene-sensitive raw foods and merchant return-policy
  defaults, while preserving platform protection for problematic goods.

### Experience, privacy, and operations

- Exact lightweight identity/social login methods and guest-history linking.
- Product category taxonomy, supported variant combinations, feed ranking,
  cold-start content, public-like eligibility, and media constraints.
- Conversation/evidence retention, deletion, buyer data access, and administrative
  access controls consistent with store-scoped privacy and dispute evidence needs.
- Notification notice semantics, deadlines/time zones, reminder schedules, push
  permissions, fallback, and delivery failures.
- Review eligibility, frequency, follow-up structure, photo moderation, reporting,
  and manipulation prevention.
- Seller-retention offer handling when a buyer cancels: price differences,
  additional payments/refunds, accepted deadlines, and unavailable stock.
- Verified provider charges/tax treatment, launch ad scope, costs and merchant
  net-margin disclosures. The 5% commission and waitlist waiver are approved in
  the linked launch commercial policy; do not reopen them as undecided.

These are explicit design/validation tasks, not permission to invent requirements
or imply an external provider has been selected.

## 9. Cross-product review scenarios

These scenarios are acceptance targets for later implementation, not results from
the existing test suite.

| ID | Scenario | Expected outcome |
| --- | --- | --- |
| MP-01 | Guest enters a shared store link, searches, negotiates, then registers | Store-exclusive results; preserved negotiation and cart after registration. |
| MP-02 | Store search has no matching item | State that no store items match; marketplace search requires an explicit action. |
| MP-03 | Merchant is away and physical store is closed | Display the distinctions; authorized Marts sales continue, pickup follows opening hours. |
| MP-04 | Buyer orders 3.5 kg from shared bulk inventory | Validate allowed increment, derive correct stock consumption, and quote the agreed quantity without guessing measure conversions. |
| MP-05 | Selected shoe variant is sold out but others exist | Do not sell the unavailable variant; alternatives require buyer selection/consent. |
| MP-06 | Cart contains three stores | Checkout/payment processes one store; the other groups remain. |
| MP-07 | Paid pickup order is ready but uncollected | Start seven-day collection clock and notify; do not start fund-release clock. |
| MP-08 | Dispatch deadline is missed | Buyer chooses cancellation/refund or explicitly agrees a new date. |
| MP-09 | Buyer opts to let seller respond to cancellation | Pause affected dispatch; cancel if no revised deal accepted in 24 hours, or sooner at buyer's choice. |
| MP-10 | Expected delivery passes, no verified handover | Do not automatically release seller funds from that expected date. |
| MP-11 | Verified handover, one item disputed | Hold its affected quantity/amount; other items continue their normal release path. |
| MP-12 | Dispute unresolved for 48 hours | Escalate to human support; no automatic winner/refund decision. |
| MP-13 | New evidence accepted during support-decision review window | Keep affected funds held through review. |
| MP-14 | Return delivered, seller remains silent for three days | Process agreed refund under applicable conditions; credit the provider-held buyer wallet after verification; bank details are collected securely only for a subsequent withdrawal. |
| MP-15 | Seller requests an available partial payout without identity documents | Permit launch Payluk payout only with current resolved/confirmed bank eligibility, actual fee consent and sufficient available proceeds. Missing bank confirmation, expiry, revocation or review holds block it. Bank confirmation never asserts identity/business verification. |
| MP-16 | Buyer reports poor experience before reviewing | Offer resolution/dispute path without blocking an honest review; later updates are comments, not replacement ratings. |
| MP-17 | Buyer requests a personalized feed | Use allowed interest/engagement signals, not other stores' private chats or negotiation patterns. |
| MP-18 | Sponsored item is shown during marketplace browsing | Label it, preserve store boundaries, and do not let paid placement influence Marts's deal decisions. |

## 10. Review checkpoint

The baseline is ready for foundation implementation under the linked plan.
Detailed data/command contracts, tests/security and observability progress together.
Resolve each blocking decision before its dependent implementation; complete the
readiness gates before production launch. Financial/delivery partner selection
does not prevent configuration, infrastructure or deterministic domain foundations.

Version history:

| Version | Date | Change |
| --- | --- | --- |
| 0.1.0 | 2026-10-19 | Initial consolidation of the wider product discussion and its relationships to Marts. |
| 0.2.0 | 2026-10-19 | Added approved frontend image/CDN/performance/SEO requirements and supporting-infrastructure direction. Earlier version preserved. |
| 0.3.0 | 2026-10-19 | Added observability and configurable integration requirements; proposed numerical/operational settings remain open. |
| 0.4.0 | 2026-10-19 | Added testing/security/readiness requirements and an actionable implementation baseline with explicit release gates. |

Decision update, 2026-10-19: Elasticsearch is the selected search engine; the
earlier engine-selection question is resolved. Hosting and version remain open.

Version update, 2026-10-19: 0.5.0 makes HTTP-only browser authentication, CSRF
protection and session lifecycle requirements explicit. No authentication code
has been migrated by this document.

Current refund amendment (18 November 2026): voluntary refunds retain the actual
original processing fee and only already-collected commission, with exact buyer
confirmation. Protected seller-fault refunds remain full entitlements. See
[launch commercial policy](launch-commercial-policy.md) for the controlling rules.


The current delivery packing, buyer pricing and paid-booking contract is detailed in
[confirmed packing and checkout](../commerce/shipbubble-packing-and-checkout.md).

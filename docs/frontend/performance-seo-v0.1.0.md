# Frontend performance, CDN, and SEO

Version: 0.1.0  
Date: 2026-10-19  
Status: Requirement direction approved; detailed implementation proposed

Companions: [product baseline v0.2.0](../product/specification-v0.2.0.md) and
[architecture v0.2.0](../architecture/design-v0.2.0.md).

## 1. Goals

Fast mobile shopping, discoverable public products/stores, efficient media delivery,
and safe horizontal scaling are first-release architectural requirements. They
must preserve merchant-exclusive storefronts, privacy, and transactional accuracy.
This document is a design contract, not evidence of implementation or achieved
performance. No CDN/search/broker service is deployed by recording these choices.

## 2. Images and other media

- Use the Next.js image pipeline or a compatible dedicated image CDN/loader, with
  responsive widths, correct `sizes`, explicit dimensions/aspect ratios, suitable
  quality, and WebP/AVIF where supported. Avoid chained transformations between
  two optimizers without a deliberate reason.
- Serve only appropriately sized derivatives in feed cards. The original upload
  is not the default thumbnail. Protect sharpness for jewellery/clothing details
  and offer an appropriate larger product-detail image.
- Prioritize the actual above-the-fold/LCP image; lazy-load offscreen images.
  Do not preload every card or assume the first feed is always identical.
- Version immutable public media URLs when content changes. Cache those URLs at
  the CDN for a long period, while retaining a documented takedown/purge mechanism.
- Validate uploads, enforce type/dimension/file-size limits, handle orientation,
  remove unnecessary metadata, and process expensive derivatives in media workers.
- Optional short product videos need posters, size/duration limits, appropriate
  encoding, restrained preload, and no simultaneous downloading of every feed video.

Object storage is the origin, not automatically the chosen image transformation
or CDN service. Existing development `r2.dev` URLs do not establish the production
asset-domain, caching, optimization, or availability configuration.

Dispute evidence, verification documents, and other private files have separate
authorized delivery paths. Do not expose them through public product image URLs,
public image optimizers, or public shared cache keys.

## 3. Cache contracts

| Content | Recommended treatment | Freshness / invalidation |
| --- | --- | --- |
| Hashed JS/CSS/font files and versioned public images | CDN/browser immutable caching | Deploy/content version changes URL |
| Public product/store/category pages and public catalog projections | Explicit server rendering/revalidation and eligible shared CDN caching | Product/store publication, price, media, policy/public facts, and moderation changes trigger invalidation/revalidation |
| Public general feed | Shared cache only for explicitly public, stable query dimensions | Short declared freshness; vary by relevant public query, not hidden user context |
| Personalized feed and private saves | User-specific response; no shared CDN response caching | Reset and preference changes respected |
| Chats, offers, accepted agreements, orders, disputes, KYC, bank details, proceeds/payouts | Authenticated participant/role access; private/no-store where applicable; no shared CDN caching | Authoritative backend state and secure client revalidation |
| Cart, checkout, payment confirmation, stock allocation | No shared cache; authoritative command validation | Database/provider validation, not CDN/search state |

Do not assume Next.js supplies the correct cache behaviour automatically. Declare
cache semantics at each route/data boundary. Never make a personalized response
public merely by omitting an obvious user ID from the URL. Authentication cookies,
authorization headers, preview modes, and query dimensions need explicit handling.

Public projections contain allowlisted data only. Private minimum prices, internal
decision rationale, other-store customer relationships, and bank information must
never enter public HTML, React payloads, structured data, image metadata, search
indexes, or shared caches.

Publish catalog-change events from the database outbox, through RabbitMQ, to
indexing and cache-invalidation workers. Use versions, retries, reconciliation,
and replay so an old event cannot restore stale/unpublished content. Unpublishing
and safety takedowns require explicit removal from origin, indexes, and caches.

Public prices/availability may lag within a declared freshness window. Show
appropriate availability context and revalidate purchases. No edge response can
authorize a negotiated deal, reserve stock, confirm payment, or promise delivery.

## 4. Rendering and frontend efficiency

- Render meaningful public product/store content on the server. Use client
  components for interactivity instead of making the entire application a client
  bundle. Keep authenticated/private views out of public rendered projections.
- Split heavy conversation, media, map/location, and merchant tooling as needed.
  Inspect bundle composition and duplicate UI frameworks; avoid rewriting libraries
  without measurement, but set a budget and prevent accidental regressions.
- Paginate the feed and load more progressively. Avoid fetching all catalog data,
  unbounded DOM growth, aggressive speculative prefetch, and concurrent media storms.
  Preserve navigation/back state without depending on a forever-growing page.
- Load fonts deliberately, with limited weights/subsets and stable fallbacks.
  Keep loading placeholders dimensionally stable to avoid layout shifts.
- Bound client retries and concurrent API requests. Handle offline/reconnect,
  slow providers, and unavailable search gracefully without duplicating commands.
- Background update delivery accelerates the interface; recovering state from the
  backend remains necessary after a missed pub/sub/WebSocket message.

Asset CDN and scalable Next rendering address different bottlenecks. SSR workers,
API connections, image transformation concurrency, and cache misses also need
capacity limits and backpressure. An asset cache alone does not make the system
elastic or highly available.

## 5. SEO and public discovery

- Public published product, store, and appropriate category pages have stable,
  crawlable routes, meaningful titles/descriptions, canonical URLs, and social
  sharing metadata. Direct store links should preview the correct merchant.
- Use unique, accurate public content, meaningful headings, useful image alt text,
  semantic navigation, and accessible controls. Keep searchable HTML available
  without requiring a user to scroll through client-only infinite content.
- Provide crawlable category/product pagination or equivalent discovery links
  alongside the feed, XML sitemaps for eligible published content, and correct
  status/redirect handling for slug changes and removed listings.
- Control filter/sort/search URL duplication deliberately. Index valuable canonical
  pages; avoid treating every filter combination as a unique indexable landing page.
- Publish accurate Product/Offer, merchant, breadcrumb, and eligible aggregate-review
  structured data. Prices/units/availability must match visible public information.
  Do not mark likes as purchase reviews or expose negotiated/private prices.
- Personalization cannot cloak materially different advertised product facts from
  search crawlers. SEO discovery uses public canonical product facts.
- Keep account, cart, checkout, conversations, orders, disputes, and merchant/admin
  workspaces out of indexing. `noindex`/robots controls are not access control.

Exact URL conventions, structured-data eligibility by category, unpublication
status policy, and canonical/filter strategy require detailed design. Search-engine
indexing is not guaranteed by adding metadata or a sitemap.

## 6. Measurement and review gates

**Proposed browser targets:** at the 75th percentile, LCP <= 2.5 seconds,
INP <= 200 milliseconds, and CLS <= 0.1. Confirm these as launch SLOs and define
measurement populations before claiming compliance. Test representative lower-end
phones and constrained networks, not only developer machines.

Combine real-user measurement with lab checks for public feed, store, product,
conversation, and checkout journeys. Track bundle/image sizes, cache hit rate,
origin load, image transformation latency, rendering errors, indexing lag, and
invalidation failures. Avoid collecting private chat or payment content in telemetry.

Acceptance examples:

1. A small-screen feed receives appropriately sized images and stable placeholders.
2. Private/personalized responses cannot be retrieved from another user's CDN cache.
3. Store search/cached pages never show competing-store products implicitly.
4. Product changes and takedowns reach eligible pages/indexes/caches with observable
   lag and replay/recovery, while checkout uses current authoritative state.
5. Public product/store content and navigation are present in server-rendered HTML;
   structured data matches the visible listing and actual verified ratings.
6. A long feed stays responsive without loading all media or growing without bounds.
7. CDN/search failure does not grant a stale price, resurrect an unpublished item,
   expose evidence, or prevent recovery of authoritative transaction status.

Open implementation choices: CDN/image provider, asset domains, hosting/cache
integration, image/video budgets, invalidation SLOs, real-user monitoring, alert
thresholds, load-test profiles, and formal availability/recovery objectives.

Version history: 0.1.0, 2026-10-19 — initial approved direction, with concrete
technical choices and numerical performance targets marked as proposals.

# E-06: frontend performance, caching and SEO

Application implementation is complete. Production verification remains open under DEC-11: the actual domain, CDN/hosting configuration, purge behaviour, deployed load and real-user measurements cannot be validated against a local server. See the [completion evidence](evidence/e-06-web-quality-2026-11-07.md) for exact results and limitations. This is not launch approval.

## Public discovery

- Published product and public storefront pages render actual public identity/content on the server. Reads are deduplicated within a request, reject redirects, use a bounded timeout and bypass server data caches. Removed products/stores return 404; failures remain failures.
- Canonical and share URLs derive only from validated `SITE_ORIGIN`, never request Host/forwarded headers. Store names/descriptions, product names/descriptions, Open Graph and Twitter metadata reflect the merchant's actual catalog.
- Store `OnlineStore` and breadcrumb JSON-LD, and product `Product` JSON-LD, escape untrusted text against script termination. Only managed public logo/product derivatives supply images. No private addresses, minimum prices, fabricated ratings, opening hours, verification or single-price offers are inferred. Quotes can vary by option, measure and negotiation; schema does not invent a binding offer. Structured data does not guarantee a search-engine rich result.
- Filtered store searches are noindex and canonicalize to their store. Private/auth/seller/account/cart/order/message/saved/support pages carry noindex metadata; private shells are dynamic where needed. Robots directives supplement actual authorization, never replace it.
- `/sitemap.xml` is a dynamic sitemap index linking the homepage and store/product shards, each capped at 1,000 identities. Product enumeration uses the same published/active-store rules as public product reads; store enumeration follows the public storefront identity route. Sold-out published products remain discoverable; checkout separately revalidates availability.
- Inventory endpoints allowlist identifiers only, validate pagination, use stable UUID ordering, and send no-store/noindex headers. No owner records or private merchant facts enter the inventory. Missing/failed upstream inventory never becomes a successful empty catalog. XML is escaped, invalid/empty shard paths return 404 and the protocol's 50,000-entry index limit fails explicitly rather than silently truncating.
- Offset shards are not one transactionally frozen crawl: concurrent inserts/deletions can shift page boundaries. The next crawl reconciles changes. No fabricated last-modified dates are emitted.

## Cache and media contract

| Resource | Application policy | Freshness / limit |
| --- | --- | --- |
| Hashed Next.js JS/CSS/fonts | Framework immutable asset caching | Changed content changes the hashed URL |
| Public managed WebP | Same-origin public route; no credentials forwarded or cookies returned on successful image response | `MEDIA_CACHE_SECONDS`, default 300 seconds, configurable 0–3600 |
| Product/store HTML and catalog facts | Request-time server rendering and `no-store` API reads | Next request sees committed price/publication/stock/store changes |
| Personalized discovery, cart, quotes, checkout, conversations, notifications and authentication | Private/no-store APIs and cookie-scoped authorization | Never eligible for shared CDN caching |
| Private evidence / review originals / merchant draft images | Separate authorized paths/storage; never the public image optimizer | Private/no-store; ownership and current visibility checked |
| Sitemap index/shards | Dynamic/no-store | Current inventory re-read on each request |

Uploads are bounded raster images; orientation/metadata are normalized, and 320/768/1600 WebP derivatives are generated. Responsive `sizes` and finite derivative loaders avoid chaining image optimizers. Feed images reserve an aspect ratio; the first card's first image is eager/high-priority and the remaining images stay lazy. Product details retain a larger image view. Existing transform, unsupported-format, private projection and media revocation checks cover these boundaries.

Public image bytes already cached may remain visible for their declared TTL after revocation. Dynamic product availability and purchases do not rely on those bytes. A production CDN must not extend that TTL or serve stale-on-error; urgent takedown requires purge or setting TTL to zero plus expiry/purge of previously cached responses. No immediate edge purge is claimed by origin tests.

## Bounded browser work

The feed requests 20 products at a time and retains five pages (at most 100 cards), with backwards pagination to revisit evicted pages. Page numbers derive from actual page parameters, not retained array length. Discovery stops at the API's 100-page bound. Inactive feed queries expire after one minute. Guest/account saved products resolve in batches of 20; unavailable saved products do not silently stop subsequent pages. Existing near-viewport quote/engagement loading and abort signals remain in place.

Plus Jakarta Sans and Inter use variable fonts; only the primary Jakarta font preloads. Poppins/Inter remain available on demand, preserving typography. The measured root preload count fell from nine to one. The loading feed reserves space to avoid moving the footer through the viewport. Store feed headings/containers respect the surrounding page's main landmark.

The real-data browser checks use 105 published products and actual managed images. They traverse more than five pages and back again, then exercise home, store, product, checkout review and an active bargaining conversation at 390px and 1440px. They run axe WCAG 2 A/AA and 2.1 A/AA checks; product saving and other labels use their visible text, and muted text retains readable contrast. Automated checks are not a full WCAG certification or a substitute for keyboard/screen-reader review.

## Configuration and reproduction

Frontend `.env.example` documents blank `SITE_ORIGIN` and `SITE_INDEXING_ENABLED=false`. Missing origin or any indexing flag other than literal `true` fails closed: robots disallows crawling, sitemap output is empty and metadata is noindex. Origin validation excludes credentials, query/fragment/path and non-HTTPS non-loopback origins.

Docker build/runtime both receive public origin/indexing settings; Compose uses `MP_SITE_ORIGIN` / `MP_SITE_INDEXING_ENABLED`. Rebuild when changing them, because root metadata/robots may be generated at build time. They are public identity settings, not secrets. Existing user-selected Compose ports are preserved.

For isolated verification only, build using the reserved synthetic origin:

```sh
SITE_ORIGIN=https://martsplaza.example SITE_INDEXING_ENABLED=true API_INTERNAL_URL=http://127.0.0.1:8011 npx --no-install next build --webpack
node --experimental-strip-types --test scripts/seo-config.test.mjs scripts/store-seo.test.mjs
SITE_ORIGIN=https://martsplaza.example SITE_INDEXING_ENABLED=true MARTSPLAZA_BROWSER_INTEGRATION=1 MARTSPLAZA_BROWSER_SEO=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npx --no-install playwright test --config playwright.config.ts
SITE_ORIGIN=https://martsplaza.example SITE_INDEXING_ENABLED=true MARTSPLAZA_BROWSER_INTEGRATION=1 MARTSPLAZA_BROWSER_WEB=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npx --no-install playwright test --config playwright.config.ts
```

The existing Backend browser harness uses only the isolated `backend_verify` database. Do not run DB verification and browser fixture cleanup concurrently. It creates synthetic merchant/buyer accounts, blocks external providers, seeds a real catalog/image/conversation, and removes its own records afterward. Do not point it at production.

Local regression budgets: each view ready within 15 seconds; observed LCP at the readiness checkpoint ≤2.5 seconds; observed CLS ≤0.1; initial script transfer ≤400 KiB; at most two font preloads; no horizontal overflow; zero automated WCAG violations in the tested state. Actual measured values, not just budget pass/fail, are retained in completion evidence. Browser cache is disabled for measured journeys. These are single-run, unthrottled local Chromium checks, not mobile-network field percentiles, capacity tests, final full-lifetime LCP/CLS, or INP measurements.

## Production handoff — DEC-11 / launch gates

Engineering/operations must complete these on the selected deployment before public launch:

1. Configure the actual HTTPS site origin at build/runtime; retain indexing off for staging. Verify production canonical/share URLs, robots, sitemap index/shards and 404s, then enable indexing deliberately. Submit the sitemap through the chosen search-console ownership process.
2. Use a standard reverse proxy/CDN for hashed assets and eligible public image routes. `MEDIA_PUBLIC_ORIGIN` must serve the public API image path and its visibility contract; it is not an unrestricted raw-bucket URL. S3-compatible object storage remains configured through the existing media adapter. Private buckets/routes stay private.
3. Cache only successful public WebP responses for the declared TTL. Bypass cookies/authorization, unsafe methods, personalized/API/HTML responses and private image paths. Preserve no-store and avoid negative caching. Test expiry and urgent purge after unpublish, store suspension, photo removal and moderation, including a genuine cache HIT followed by revocation.
4. Measure on the deployed representative catalog with realistic mobile network/CPU and concurrent traffic. Target p75 LCP ≤2.5s, INP ≤200ms and CLS ≤0.1, and verify API/SSR connection/load budgets. Add field collection and alert ownership through E-07/launch observability without recording private chat/payment content.
5. Manually test keyboard navigation, dialogs, focus restoration, screen-reader names, zoom and themes, including axe's incomplete/manual-review findings. Test 320px and real devices as part of release acceptance.
6. Rerun bargaining and complete paid checkout/financial fulfilment with the configured model/financial/delivery partners. Current measurements cover negotiation UI/message persistence and checkout review only; they do not establish model, payment, escrow, delivery or refund-provider latency/reliability.

DEC-11 remains open and E-06 is **implemented**, not production verified. These deployment-dependent items remain visible in the tracker and release gates; they are not silently discarded or treated as completed by local evidence.

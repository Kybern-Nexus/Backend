# E-01 completion — 2026-10-26

E-01 completes marketplace discovery and exclusive storefront scope. This report
supersedes the remaining E-01 limitations in the historical product-detail slice.
Approved UI source: version 41, `3195cd56e4e05857af720120fc2307a3800d781d`.
Exact reviewed source hashes are in `e-01-completion-source-snapshot.json`.

## Delivered and reviewed

- Live feed/store/product APIs, explicit store/marketplace navigation and store-only
  search, filters and related products. An empty scoped search never widens scope.
- Optional interests, nationwide/state/exact-location/explicit nearby filters,
  For you/Latest ordering and truthful search relevance. Signed-in preferences
  persist privately; guests use this device. Geolocation requires a deliberate
  action. Merchant coordinates are supplied facts; addresses are never guessed.
- Personalization defaults off, uses selected interests and bounded public product
  view/positive like/save signals, and supports disabling/resetting. Ranking does
  not read chats, negotiations, purchases at other stores or private price floors.
  Account-specific cache keys prevent personalized results crossing sessions.
- Store presence, order acceptance and physical hours stay distinct. MP-02/03/17
  are exercised through real merchant/buyer flows and negative scope checks.
- Owned product galleries support up to eight photos, ordering, cover selection,
  removal, responsive derivatives and accessible enlargement/navigation. Versioned
  commands and durable upload receipts survive a lost commit acknowledgement;
  retries neither duplicate photos nor discard committed files.
- PricePal's local public-comparison source requires privileged reviewed canonical
  identity, condition, delivery basis and exact unit equivalence. Changed facts,
  missing/expired/revoked provenance, unavailable stock and incompatible quantities
  fail closed. There is no automatic text-based equivalence or merchant writer.
  No real catalog mappings were invented; missing reviewed facts remain unknown.

## Validation

Final results are recorded in tracker evidence E-E01-002.

- Full backend: **523 passed** (54.97 seconds).
- Fresh and guarded migration verification: passed through `e01c20261025c`.
- Production build/TypeScript: passed; lint baseline unchanged.
- Independent final discovery/gallery ownership, scope and privacy review: no blockers.

The first full browser run exposed shared synthetic-account login-budget exhaustion;
the discovery case now owns a separate synthetic buyer. Production login limits
were not relaxed. The final full-suite result is recorded below.

 Backend tests include
real PostgreSQL, Redis, Elasticsearch and isolated RabbitMQ integration. Browser
flows create synthetic merchant/buyer accounts, consume actual APIs and clean up.
Migration checks cover fresh upgrade, empty downgrade/re-upgrade and refusal to
lose populated preferences, coordinates, canonical provenance or gallery receipts.
A transaction-backed privacy regression inserts encrypted private conversation and
negotiation data and proves both unchanged ranking and no private-table reads.

Production build/TypeScript passed. Lint retains four existing errors and one
warning; no suppressions or new allowances were added. Dark nearby-feed and live
product-gallery captures were inspected against the approved layout. Test photo
colors and synthetic names are fixtures, not shipped product content.

## Boundaries and next work

MP-18 paid-placement checks are not applicable to this organic feed: no ads
producer exists. Future ads must be clearly labelled, excluded from storefronts
and excluded from PricePal authority. Public counted likes/reviews remain E-02;
local saved/liked state and opt-in ranking signals do not claim global counts.
C-01 financial/provider blockers and planned C-02 remain unchanged: no payment,
order completion, stock hold or wallet success is fabricated. Release-wide SEO,
performance and operational gates remain tracked separately.

Changes are local, uncommitted and unpushed. Restoring existing application
containers after isolated verification does not deploy these source changes.

Final full browser suite: **25 passed**. All three E-01 acceptance criteria are verified.

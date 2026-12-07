# Seller listing usability — 2026-12-07

## Findings and implementation

The editor required seller-created SKUs, showed option configuration for simple
products, used ambiguous stock terminology, and could flatten saved attributes
and inherited price/minimum settings. Existing stock was not editable in the
listing and legacy category fallbacks could silently replace categories.

The default flow now asks for product information, photos, Selling Price and
Available Quantity, retaining negotiation settings. A No/Yes question reveals
Product Variations only when needed. Named colour/size/flavour combinations can
be generated, with independent stock/prices/minimums and optional custom codes.
Advanced Settings contains Product Code customization and explicit selling-unit
configuration. Default replaces Standard in display; existing records retain
their stored attributes and codes. Removal of saved options means deactivation.

Backend generation, uniqueness enforcement, correction auditing, reservation and
concurrency guards accompany the interface. No database migration or checkout
contract change is required. Code uniqueness remains per product by product-owner
confirmation. Product photos remain shared across options; no unsupported
variant-photo capability is implied.

## Source references

Backend: `api/modules/catalog/{schemas,service,http}.py`, `main.py`,
`verification/test_listing_usability.py` and the catalog precision contract.

Frontend: `components/products/ProductEditor.{tsx,module.css}`,
`ListingVariations.tsx`, `ProductControls.tsx`, `lib/listing.ts`,
`components/ui/customSelect.tsx`, inventory/dashboard labels, add-product route
metadata, and listing/identity/editor browser verification files.

## Validation

- Freshly migrated private PostgreSQL schema: 148 targeted tests passed across
  listing usability, catalog, negotiation, offers, reservations, commerce ledger,
  checkout and public-catalog security. Includes actual FastAPI HTTP tests with
  cookie authentication/CSRF, concurrent generated/custom codes, collision
  retries, stale versions, exact conversions, stock replay and held stock.
- Desktop/mobile listing browser checks exercise the actual editor with
  contract-shaped HTTP fixtures. This is UI evidence, not a live-provider test.
  Includes light/dark, keyboard/focus, no horizontal overflow, axe serious/critical
  checks, simple/optioned listings, zero stock, saved override preservation and
  conflict feedback. Final counts recorded in the tracker entry.
- Shared controls and broader UI regressions, TypeScript, focused ESLint,
  configured backend Ruff security checks and production builds are recorded
  with their final results in the tracker entry.
- No production data or provider accounts modified. No credentials included.

Screenshots are in Frontend `docs/design/seller-listing-usability/`, with before,
after and dark-mode desktop/mobile views. The initial baseline harness used a
plain page background; the final harness mirrors the app layout's theme classes.

## Scope and remaining considerations

New combination generation is bounded to 100 per operation to prevent accidental
explosions; existing larger catalogs are not truncated. Custom measured units
still require explicit conversion facts. Stock changes that cannot be represented
exactly using saved selling units require correcting the unit setup first.

Automated mobile emulation and axe checks do not replace a final first-time seller
walkthrough on a physical phone. Live payment/shipping evidence remains tracked
separately; this change does not claim launch-wide verification.

## Final results

- Backend: **148 passed** (29.00 s), freshly migrated private schema.
- Listing browser: **20 passed** (59.6 s), desktop and mobile.
- Shared-control/fulfilment browser: **48 passed**; additional review UI: **16 passed**.
- Actual API/database/photo workflow: **1 passed** (22.0 s test; 1.0 min including startup).
- Frontend unit suite: **41 passed**.
- Next production build, final Cloudflare/Vinext production build, regenerated
  Next route types, TypeScript, focused ESLint, backend configured Ruff security
  and undefined-name checks: **passed**.
- Screenshot directory contains before/after light and final dark-mode views for
  desktop and mobile. No credentials or production records are in screenshots.

An initial duplicate-code UI test used an exact label that omitted the option
name; it was corrected to address the displayed, option-specific label. The
final full 20-test run passed with the duplicate/save/focus assertions unchanged.
Cloudflare runtime tests use a writable temporary XDG configuration directory in
this sandbox; no runtime/application workaround was added.

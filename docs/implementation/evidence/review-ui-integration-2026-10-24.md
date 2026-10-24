# Review of pulled UI and C-01 integration (2026-10-24)

## Revisions and approved reference

The existing work was committed before pulling: Backend `202237c`, Frontend
`c345268`. Backend origin/development had no incoming commits. Frontend incoming
`db8060b` and `4ee06bb` were merged as `39ca3bd` without conflicts.

The approved source is https://martsplaza-design-preview.cuddlymochi19.chatgpt.site,
Sites version 41 / source `3195cd56e4e05857af720120fc2307a3800d781d`.
Read access used the owner's connected Sites account; no sharing, publication,
source edits or token rotation was performed on the preview. The other chat's
three local reference paths do not exist in this environment. The approved
HTML/JS/CSS were downloaded outside the repositories solely for inspection.
Frontend `docs/design/approved-ui.md` and AGENTS.md persist the source for future
work. The charcoal header, supplied logo, semantic palette, typography, auth
panels, feed rails/cards and merchant wizard structure follow this reference.
Prototype notices/sample controls are intentionally absent from the working app.

## Corrections

- Feed: the search endpoint itself was valid; its mapping was wrong. It now uses
  typed public catalog/search DTOs, proper store identity and negotiated flags,
  managed image variants and exact server quotes. Empty/error results never
  retain or inject sample products. Pagination and store-scoped search are wired.
- Removed invented stock, like counts, timestamps, ratings and verification
  identities. Likes/saves explicitly remain device-local until their tracked
  APIs exist; saved finds resolve live public products. Outages stay errors.
- Reconnected product-specific PricePal offer creation and the real guest/account
  cart. No message is posted after a failed negotiation creation.
- Replaced the static product page with a live public product route and added
  store-scoped storefront and saved-find routes. Store searches/filters carry
  store_id; a visible link returns to marketplace discovery. New navigation never
  substitutes synthetic IDs. Orders/notifications not implemented are unavailable.
- Merchant wizard: starts with empty merchant facts, reads existing ownership,
  blocks skipped steps, parses the actual `data.id` response and refuses false
  success on API failure. A failed create reconciles ownership before retry;
  logo upload errors never become a locally saved logo. Upload/removal persist
  through the managed media API; reload resumes an already created store. Store
  identity is shown by name, not a raw ID. No duplicate-submit form handlers.
- Verification resend accepts an editable email after reload; invalid links never
  display success. Error text does not invent a configured token lifetime.
- Buyer-to-merchant uses role/upgrade, rotates browser-session state correctly and
  clears stale CSRF/cache state. Google-start failures are visible, not unhandled
  promises. No live Google/AI/payment/delivery provider was called during QA.
- Theme/device preferences use subscribed external state rather than cascading
  mount effects. Managed image sizing uses the supplied variants. Header search
  has an accessible label; mobile navigation fits small viewports.
- No new lint allowances. Four resolved auth findings were removed from the
  baseline; remaining five errors and one warning are pre-existing components.

## Limits

This review covers the pulled auth/feed/store-setup screens and their functional
navigation. It does not claim every screen in the much larger prototype is now
implemented or pixel-identical. Store/product routes provide live browsing and
purchase-entry behavior; later design iterations still need their full approved
detail layouts and remaining capabilities. C-01 retains its existing financial,
final payable checkout, stock-coordination and provider/retention dependencies;
no order, charge, custody capability or platform delivery service was invented.

Validation counts and final source hashes follow in E-C01-007.

## Final validation

- Merged frontend production build, including TypeScript: passed.
- Real local-API browser integration: **20 passed**. Includes actual cookie/CSRF
  auth, verified registration/reset, role selection and merchant upgrade,
  create failure/retry, persisted managed logo after reload, catalog/search,
  product-specific negotiation failure isolation, guest cart carryover and
  fulfilment review validation. The new discovery case checks live product/store
  routes, device saves, store-scoped search input, 320/390/1440px overflow bounds,
  dark mode, empty error state on catalog outage and visible Google-start errors.
- Lint baseline: passed with **five existing errors and one warning**, reduced
  from nine errors/one warning. No new allowance was added. Full lint still fails
  the five known legacy findings.
- Backend application source was unchanged by this pull/review. The **475-test**
  backend verification from E-C01-006 remains its baseline; it was not rerun just
  to repeat unchanged checks. The 20 browser cases exercised its actual local API.
- Tracker and whitespace/source-integrity checks pass. No new migration.
- API, worker, dispatcher, indexer and frontend containers were restored after
  build QA; existing images are not a deployment of this source.

No live provider charge, AI/Google call, platform delivery booking or financial
capability is claimed. C-01 remains in progress with its existing deferred-work
matrix. Source hashes: `review-ui-source-snapshot-2026-10-24.json`, E-C01-007.

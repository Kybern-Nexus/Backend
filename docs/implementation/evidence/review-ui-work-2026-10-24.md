# ui-work integration review — 2026-10-24

Reviewed Frontend ui-work through `63f062de4ec6117692a365472771611ec28f5fdf`
(including the earlier `4bccc07` merchant restructure)
against development `5cdd12c`; Backend base `67b479d`. The merge preserves the
approved Sites version 41 merchant layouts and the earlier live auth/feed/cart
work. Both frontend branches are synchronized by a normal merge, without force.

The final incoming updates merge development, remove the ambiguous store route,
update canonical homepage links and refresh the approved logo/mark. Those changes
are retained; overlapping marketplace/storefront merges keep the reviewed live
components. The SVGs parse and contain no script or foreignObject elements.

## Review corrections

- Consolidated marketplace, merchant, conversations, product and store routes;
  retained canonical live product/store routes and redirected legacy aliases.
- Preserved the incoming merchant dashboard, inventory and product editor
  structure while replacing demo/localStorage records and fake financial actions
  with real API state or explicit unavailable states.
- Creation writes draft, variants, exact selling units and opening stock, managed
  cover image, then optionally publishes. Partial failures retain the confirmed
  draft; uncertain creation acknowledgements block blind duplicate creation.
- Editing uses one shared set of versioned catalog controls, including exact
  stock arithmetic and replay-safe stock commands. Archive/restore persist.
- Added a private, no-store merchant product-detail endpoint with ownership
  enforcement; foreign merchants receive 404. No database migration required.
- Storefront reads the requested public store, scopes discovery to that store,
  and displays actual merchant facts without invented badges/reviews/hours.
- Final repeated browser QA exposed a store/catalog lock overlap: async store
  handlers performed synchronous SQLAlchemy work on the event loop, preventing
  another request from closing its transaction. Converted the four synchronous
  store lifecycle handlers to normal `def` routes so FastAPI runs them in its
  worker pool. The isolated stalled run was stopped and its DB sessions released
  before rerunning verification.
- Restored signed-out protected-page redirects to login. Sessions remain
  HTTP-only; private price floors stay out of public catalog responses.
- Merchant availability persists through the real store API. No frontend
  sample balance, payout or order claims substitute for incomplete providers.

## Validation and scope

- Full isolated backend verification: 475 passed.
- Full real-browser integration suite: 21 passed, including creation/editing,
  replay after lost stock acknowledgement, cookie sessions, registration/reset,
  store setup/logo, PricePal agreements, cart/checkout review, responsive public
  pages, persisted availability and honest catalog/save outage states.
- Production Next.js webpack build, TypeScript and lint baseline checked.
  Baseline retains four pre-existing errors and one warning; no new allowances.
- Tracker and whitespace checks performed; ignored environment files excluded.

Exact reviewed source hashes are in `review-ui-work-source-snapshot.json`.
No live Google/model/payment/delivery provider transaction was performed. This
review does not certify every prototype screen or production readiness. C-01
remains in progress with DEC-12, financial/stock coordination and provider
boundaries unchanged. Local Compose port customizations are preserved.

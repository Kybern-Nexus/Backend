# E-01 live approved product detail — 2026-10-25

## Scope

Continues from Backend `de61230` and Frontend `a50788b` plus the validated,
uncommitted C-01 checkout UI checkpoint (E-C01-009). Exact final working-tree
hashes are recorded separately. E-01 remains in progress; preference/location
ranking and canonical comparison evidence are not invented by this slice.

The approved source is Sites version 41, source
`3195cd56e4e05857af720120fc2307a3800d781d`, recorded in Frontend's design reference.
Inspected product-detail.js/css and product-gallery.js. Executed the downloaded
prototype read-only: product → quantity change → photo enlargement → add at
listed price → cart; desktop and 390px screenshots were inspected. The mobile
prototype had no horizontal overflow. No hosted preview was modified.

## Implemented

- Replaced the feed-card product route with the approved two-column gallery and
  purchase structure, merchant identity, product details/measurements, disclosure
  sections and explicitly store-scoped related products. Existing device saves
  remain labelled device-local; reviews and badges are not fabricated.
- Real options, selling units and exact decimal quantities drive cancellable,
  selection-keyed server quotes. Failed, pending or obsolete quotes never keep
  cart/negotiation actions enabled. Existing cart and PricePal APIs are consumed.
- Public catalog now returns actual store location and per-unit purchasability;
  variant availability requires a feasible selling unit rather than merely
  positive residual stock. No raw public stock count or private minimum is added.
- Product-page header search carries the query into the same store; storefront
  deep links restore it without widening search scope. Browser coverage checks
  actual Elasticsearch results contain only that merchant’s products.
- Default feed selections also choose an available measure and its valid minimum.
  A fresh server quote remains the authority; availability hints are not holds.
- Managed cover photo uses existing trusted media derivatives, responsive sizes
  and enlargement. Only the existing real cover is shown; no sample thumbnails,
  ratings, sales counts or multi-photo inventory are invented.
- Actual product/store names and description feed public metadata through a
  shared cached no-store loader. Private IDs remain only in transport and routes.

## Verification boundary

The full backend suite, production build, lint baseline and full browser suite
are recorded in E-E01-001. New browser coverage creates a merchant product with
two variants and kg/custom-bowl measures through real APIs, adds stock, uploads
managed media and publishes; a separate buyer selects exact quantities, adds to
cart, saves, tests failures/obsolete quotes and navigates to the correct store.
Synthetic records use real local PostgreSQL/Redis/Elasticsearch/RabbitMQ and are
cleaned after tests. No live model, email, Google, payment or delivery provider is
required. The current cover-only media contract is a remaining design capability
limit. Optional interests/location and personalized projections remain later E-01
work, including consent and permitted ranking signals. C-01/C-02 financial and
provider decisions retain their existing scope and dependencies.

Visual inspection also corrected related-cover sizing so product names cannot be
clipped. Browser assertions scroll the related title into view and verify it is
visible; final desktop/mobile captures start at the top of the page.

Long store names are constrained in the shared context header and wrapped in
product breadcrumbs; mobile search uses the same store scope and accessible
label as desktop. No body-wide overflow hiding is used to mask layout problems.

## Final verification

- Full isolated backend verification: **485 passed** in 46.64 seconds.
- Final production build and TypeScript: passed.
- Final full browser verification: **23 passed** in 1.8 minutes. The focused
  product/store/catalog run also passed three cases before the full rerun.
- Store-context search preserves its query and real Elasticsearch response scope;
  related title visibility and 320/390/1440px no-overflow assertions pass.
- Actual dark desktop and mobile product screenshots inspected against the
  approved reference. Real test media, not prototype product photography, appears
  in those live captures.
- Lint baseline unchanged: four existing errors and one warning. No allowances
  added. Changed catalog service Ruff F, tracker, whitespace, ignored-environment,
  credential-pattern and source-hash checks pass.
- Changes remain local and uncommitted/unpushed. Existing cloud app images are
  restored after testing; this checkpoint does not claim a new deployment.

## Follow-up completion

The historical limitations above are superseded by [E-01 completion](e-01-completion.md),
including optional discovery, privacy verification and owned multi-photo galleries.

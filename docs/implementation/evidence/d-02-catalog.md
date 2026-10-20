# D-02 — variants, units and inventory

Date: 2026-10-20 UTC. Result: verified locally. Base commits are the pushed D-01
checkpoints: Backend `9022868`, Frontend `17a7b21`. D-02 changes remain local.
Exact source and running images: [manifest](d-02-source-snapshot.json).
[Precision/inventory contract](../../catalog/precision-and-inventory-v0.1.0.md).

## Acceptance results

1. **Passed — exact schemas, shared stock and private minima.** Authoritative
   relational catalog products, independently stocked variants, explicit merchant
   units/conversions and immutable movement history replace the active legacy
   product HTTP flow. NGN prices use exact integer kobo; quantities/conversions
   use bounded six-decimal NUMERIC, plain decimal inputs and rational line pricing.
   Counted goods cannot consume fractional base items. Publication checks every
   active variant/unit, including inherited/overridden positive effective private
   minima no higher than asking price. Listed quotes are also raised to the
   authority ceiling if fractional-kobo rounding would put them below the floor.
   Buyer DTOs never include private minima or merchant stock/sales history.
2. **Passed — publication, authorization and external stock history.** Draft,
   published and archived states are owner-only, current-cookie/CSRF protected,
   optimistic-versioned writes. Store and product/variant locks protect suspension
   and concurrent mutation. Restock, external sale, damage/loss and signed
   corrections atomically update balances, history and versions. External sales
   have explicit merchant provenance, optional private sale amounts and no
   platform payment/order/commission. UUID command identity plus canonical
   fingerprints prevent retry duplication; payload mismatch/stale versions fail.
   History UPDATE/direct DELETE is forbidden by a PostgreSQL trigger; parent
   aggregate cascade is allowed for controlled database cleanup/retention, never
   a merchant hard-delete API. The `/inventory` merchant screen uses the real API
   for product drafts/pricing, variants, measures, activation, publication and
   stock history. Obsolete browser localStorage-only product entry routes redirect
   there. Disabled measures stay in owner/history views but cannot be quoted.
3. **Passed — fractions, competition and unavailable selections.** Real database
   checks exercise 3.5 kg and equivalent merchant cups sharing one balance,
   nonrepresentable conversion rejection, whole-item restrictions, exact kobo
   rounding, inactive/wrong selections, unpublished/suspended stores, replay,
   competing sales and same-command concurrency. Balances cannot go below reserved
   stock. Quotes observe current availability and explicitly secure no stock;
   provider/payment/reservation races remain C-02/DEC-01, not completed here.

## Verification

Python 3.14.8, Node 24.22.0, Next 16.4.2, Playwright 1.64.1/system Chromium.
Tests use backend_verify, Redis DB15 and the dedicated RabbitMQ verification
vhost/UUID queues. Browser users/stores/products are UUID-scoped synthetic data;
cleanup removes only those aggregates. Real provider HTTP/mail are prohibited.

- `.venv/bin/python scripts/run_local_broker_verification.py`: **133 passed,
  zero skipped**, 26.31s. Includes catalog, real PostgreSQL concurrency/rollback,
  direct SQL invariants/history protection, HTTP authorization/CSRF and the
  existing broker/worker suite. In-memory real OTel SDK checks verify bounded
  catalog metrics/spans and absence of private canaries on both success/failure.
- `npm run build -- --webpack`: passed compilation, TypeScript and standalone
  output (21 routes). The restricted cloud host's Turbopack socket limitation is
  unchanged; no fresh canonical Docker builder run is claimed.
- `MARTSPLAZA_BROWSER_INTEGRATION=1
  PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e`:
  **5 passed**, 20.0s. Four real identity checks remain passing. The new catalog
  journey signs in a merchant, creates a store/draft/variant, restocks 10 kg,
  publishes, quotes 3.5 kg, records an external sale, rejects insufficient stock
  and simulates a committed deduction with a lost HTTP response. Inventory refetch
  shows six kg and retry reuses the original command/version; no second deduction.
- Baseline Playwright suite: **3 passed**, 6.5s. Browser traces/screenshots off.
- `npm run type-check` passed. `npm run lint:baseline` passed with **13 existing
  errors and 1 warning**. Five errors/one warning allowance were removed with the
  obsolete editor routes; no allowances were added. Full lint still fails.
- A UUID scratch database completed fresh `alembic upgrade head`,
  `alembic downgrade b97c2365d4f8`, `alembic upgrade head`; head
  `ca8d3476e5f9` and history guard verified, scratch database dropped. Existing
  application volumes/data were preserved. Normal development Compose migration
  also completed at `ca8d3476e5f9`.
- Local backend source-only image refresh validated every installed runtime pin;
  frontend image received the verified standalone/static/public build. Both were
  flattened for this VFS host. No dependency changes or new canonical clean-image
  build are claimed. All 13 changed/new backend application files matched the
  running API by SHA-256; running frontend BUILD_ID matched the tested build.
- Full Compose startup/readiness and `ops/verify_dev_stack.py` passed: API,
  frontend, dependencies, administrative denial, Elasticsearch write/read and
  OTLP/Collector-to-Tempo export. Final Docker proxy checks passed catalog public
  reads, unauthorized merchant denial, legacy product route retirement and quote
  execution; no real accounts or order/payment operations were used.
- A real catalog.quote failure probe produced the bounded operation counter in
  Prometheus through the running API/Collector. Exact counts, IDs, quantities,
  SKU, reasons and minima are not metric labels.
- Selected Ruff F401/F821 checks, both whitespace checks and tracker validation
  passed. [Service snapshot](d-02-services.txt) records final local state.

Early verification caught an implicit legacy ProductImage registration dependency,
which is now explicitly retained while legacy commerce is replaced; then all
checks passed. Browser checks also corrected explicit select labels and scoped
stock assertions away from identical history cells. The lost-response check uses
an explicit inventory refresh, not a synthetic focus event that leaves browser
visibility unchanged.

## Limits and subsequent modules

Legacy product rows/localStorage drafts are not imported into the new authority.
Existing historical ORM commerce tables/tests remain until P/C/T modules replace
them. This is a catalog/stock foundation and merchant entry screen, not completed
buyer discovery/storefront, checkout or PricePal UI. Category attributes support
bounded structured facts; broader category forms and merchandising UX remain
E-01/E-03. No search work is emitted to a missing consumer: versions are ready for
D-03's outbox/projection/reindex contract.

DEC-02 resolves catalog representation/rounding only. Financial fee/discount/
delivery/partial-refund distribution remains explicitly open DEC-12 and is added
to affected commerce/financial task dependencies. No provider custody or payment
race protocol is implicitly selected. Browser pending command identity survives
refetch while the page stays open; after reload/navigation, inspect history before
re-entering an uncertain movement.

This small cloud host retains VFS disk/build constraints. The retained Tempo
container accumulated five restarts after D-01's earlier short sizing observation;
its last start was 20:29 UTC and it was ready/exporting during D-02's final checks.
The historical global OOM-kill counter was 338 and did not increase in the final
check interval. Sustained telemetry sizing and workload capacity remain open
R-02; local readiness must not be presented as production capacity clearance.
All release/security/real-provider gates remain pending. No D-02 push or
production deployment occurred.

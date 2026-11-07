# E-06 application completion — 7 November 2026

Application scope complete; production verification remains deferred under DEC-11. This report describes the working tree based on Backend `054f658` / Frontend `bc4ec0e`, committed with this report. It includes the accumulated E-05 notification foundation, whose separate evidence remains applicable.

## Scope

Public product/store metadata, canonical/share URLs and safe structured data; bounded current public sitemap inventories/shards; private/indexing boundaries; responsive finite-width managed media; current catalog reads and bounded cache freshness; five-page feed retention with backward access; saved-product request batching; reduced font preloads; stable feed loading layout; and accessible names/contrast/landmarks preserving approved components.

The implementation contract and production checklist are in [web performance and SEO](../web-performance-seo.md).

## Validation

- Production Next.js 16.4.2 webpack build passed on Node 24.22.0; TypeScript, focused ESLint and Prettier passed.
- Catalog/notification/delivery/recovery/telemetry/conversation regression selection: **137 passed, 1 skipped in 42.72s**. The skip remains unverified; this is not a full-suite claim.
- Catalog/browser-session cache regression selection: **37 passed in 7.27s**, overlapping the catalog selection above.
- Targeted catalog sitemap/current facts and media transformation/visibility checks: **4 passed, 36 deselected in 2.53s**.
- Public origin/indexing and structured-data/share-image policy files passed.
- Real-API SEO: **2 passed in 17.7s**, covering store/product sitemap inclusion, canonical/private controls, safe server structured data and immutable hashed JavaScript delivery.
- Real-API notification inbox/preferences/conflict/safe conversation navigation regression: **1 passed in 28.6s**. Browser push permission/subscription boundaries are simulated; actual API/session/storage are used.
- Real-API web quality: **3 journeys passed in 1.0m**. One exercised 105 products through six feed pages and back, with a maximum of 100 retained cards, actual WebP delivery and invalid-width rejection. Two exercised five views each at 390px / 1440px with the Chromium browser cache disabled.
- Ten automated axe 4.14.0 WCAG 2 A/AA and 2.1 A/AA audits reported zero violations in the tested states. Incomplete findings (ARIA applicability, contrast and accessible-name manual review) remain recorded, not suppressed.

## Measured views

Single local, unthrottled observations. Ready time includes the named UI readiness condition and visible image/font decoding. Bargaining includes a real stored buyer message; checkout is a real review after reload, with no paid provider call. LCP/CLS are observed at that checkpoint, not finalized field metrics or percentiles. JavaScript transfer includes script resources, not every byte of an end-to-end transaction.

| View | Width | Ready ms | Observed LCP ms | Observed CLS | Script transfer KiB | Font preloads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| home | 390 | 1158 | 1092 | 0.0000 | 232.9 | 1 |
| store | 390 | 820 | 200 | 0.0000 | 239.0 | 1 |
| product | 390 | 722 | 380 | 0.0000 | 229.3 | 1 |
| checkout-review | 390 | 621 | 392 | 0.0000 | 213.1 | 1 |
| bargaining | 390 | 1237 | 360 | 0.0941 | 248.9 | 1 |
| home | 1440 | 1294 | 596 | 0.0036 | 232.9 | 1 |
| store | 1440 | 930 | 264 | 0.0012 | 239.0 | 1 |
| product | 1440 | 1021 | 308 | 0.0030 | 249.3 | 1 |
| checkout-review | 1440 | 612 | 392 | 0.0012 | 213.1 | 1 |
| bargaining | 1440 | 1111 | 168 | 0.0540 | 248.9 | 1 |

The [sanitized machine-readable measurements](e-06-web-metrics-2026-11-07.json) retain all ten samples and audit outcomes. No private chat text, account credentials, cookies or provider keys are included.

## Problems corrected during acceptance

The initial mobile homepage CLS was 0.204; reserving loading space reduced it to zero in the final mobile run. Root font preloads fell from nine to one. Automated audits exposed visible-text/ARIA-name conflicts in store/product/conversation controls and insufficient muted-text contrast; application markup/styles were fixed. Existing interaction tests now locate the actual visible store/save state rather than preserving an inaccurate label. No accessibility rule or CLS budget was disabled to make the tests pass.

## Explicit remaining production acceptance

DEC-11 remains open. Actual domain/indexing activation, CDN cache HIT/expiry/purge, urgent image takedown, deployed mobile/concurrency budgets, field INP/p75 measurements and manual keyboard/screen-reader/theme/device review belong to the deployment/release gates. Provider-backed model/payment/escrow/delivery/refund latency remains outside local review/message timing. No live CDN, model or financial-provider call was made by these journeys. E-06 is **implemented**, not production verified.

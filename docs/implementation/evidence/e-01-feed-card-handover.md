# Approved homepage feed-card correction — 2026-10-26

Frontend development `3d354c9` adds the owner's repository handover at
`MartsPlaza-design-handoff-2026-10-24/`. Its manifest source is
`ab5923a176a330c1ee046b9f8a39c5c6b35e8c15`. START-HERE, social-feed.js,
styles.css purchase-action overrides, gallery code and brand reference were read.
This follow-up fixes the product panel; historical E-01 acceptance is retained.

## Changes

- The product name/price and purchase actions now share the bordered panel.
  Talk price is outlined; cart action is primary, with responsive full-row actions
  on small screens, wrapped product names and explicit dark-theme text color.
- Measured/multi-option goods deliberately open product selection. A count item
  with one available variant/unit can use the real cart API directly. Pending/error
  quotes never authorize a direct addition. Existing cookie/CSRF/guest behavior
  and server authority remain unchanged; no stock hold is created.
- The feed consumes the actual trusted gallery, retaining responsive image
  derivatives and lazy image loading. The modal bundle is loaded on demand.
  Quote requests begin only near the viewport and share a bounded 30-second query
  freshness window. No load/SLO certification is claimed.
- The missing-photo illustration no longer labels an already published product
  as a draft. Sample like counts, ratings and verification badges remain excluded.
- The handover remains reference-only. Its standalone demo JS is excluded from
  application ESLint rather than shipped or integrated as product state. No
  application lint allowances were increased and no Compose ports changed.

## Verification

- Production build and TypeScript passed after the final dark-theme correction.
- Full browser suite: **25 passed** (2.2 minutes) before the final color-only
  correction and additional assertions.
- Final focused suite: **5 passed** (46.1 seconds), covering merchant catalog/store,
  approved feed at 320/390/1440px, discovery/direct count-item cart addition, and
  feed/product gallery navigation. These consume real local APIs and synthetic
  accounts; no external model/payment/carrier service is used.
- The updated dark card capture was visually inspected. Synthetic red photo is
  managed test media, not sample merchant content. The final screenshot confirms
  readable product/price and grouped controls; the desktop sticky header partly
  occludes the top of the element capture, so it is not full-header visual proof.
- Lint baseline: unchanged four existing errors and one warning. Whitespace and
  tracker checks pass. Backend runtime is unchanged; only requirements/tracker/
  research documentation changed, so the backend suite was not needlessly repeated.

Commands: `NODE_EXTRA_CA_CERTS="$CODEX_PROXY_CERT" npm run build -- --webpack`;
`npm run lint:baseline`;
`MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e -- --max-failures=1`;
final focused command adds
`--grep 'merchant catalog shares|merchant creates a store|approved feed routes|discovery preferences persist|merchant gallery order'`.
Exact final source hashes are in `e-01-feed-card-source-snapshot.json`.
Changes are uncommitted/unpushed; existing application images restored after tests
are not a deployment of these pending changes.

## Work sequencing

The product owner requested explicit explanation rather than silently skipping
planned tasks. The tracker now states unfinished task/decision dependencies and
points to `../sequence-and-blockers.md`, including portions that can proceed
independently. Current focus returns to C-01 clarification, not an unexplained
jump to the next experience task. Akure launch delivery and the waitlist waiver
are recorded in product documents; proposed financial rules remain unapproved.

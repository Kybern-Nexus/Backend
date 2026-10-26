# C-01 approved cart and checkout UI — 2026-10-25

## Scope and design reference

Frontend base `a50788b`, Backend base `de61230`. The approved design source is
Sites version 41 / source `3195cd56e4e05857af720120fc2307a3800d781d`, recorded
in Frontend/docs/design/approved-ui.md. The cart/checkout source and styles are
used as the visual reference. Prototype data and payment success remain excluded.

Cart and review pages now use the approved store cards, receiving details,
two-column desktop layout, responsive summary, shared navigation, semantic theme
tokens and exact monetary display. Normal-price quantities are explicit versioned
API updates with exact decimal strings. Accepted deal quantities remain fixed;
changing them requires a new negotiation. Stale revisions are never silently
replayed. Refresh, sign-in carryover, guest recovery and honest error states remain.
Review validation never becomes stock or payment authority. Private routes are
excluded from search indexing.

## API corrections

- Authenticated and guest cart ownership row locks run off the ASGI event loop.
  Regression cases hold real PostgreSQL locks and prove an event-loop cleanup
  callback can release them. Sessions remain sequential within each request.
- Listed cart names refresh from live catalog/store facts without rewriting cart
  intent or revision. Accepted agreement product/variant/unit names stay frozen.
- Changed minimum quantity or increment makes a saved review `changed` instead of
  leaking an unexpected HTTP 422 from revalidation.

## Verification

Final commands, counts and source hashes are recorded with E-C01-009. Synthetic
merchant/buyer identities, local PostgreSQL/Redis/Elasticsearch/RabbitMQ and browser
sessions are used. No live model, Google, email, payment or delivery provider call
is needed. Synthetic fixtures are cleaned after successful runs.

C-01 remains in progress. DEC-12 allocation, final payable orders, payment/stock
coordination, platform delivery provider and retention boundaries remain as
recorded in c-01-completion-boundaries.md. No financial policy is invented here.

## Design walkthrough

Executed the downloaded approved prototype read-only on local port 3012 with
Chromium: product → add listed price → store-grouped cart → checkout → buyer
sign-in → continue → receiving details. Captured desktop cart and checkout and
390px checkout screenshots under `/tmp/approved-*.png`; mobile had no horizontal
overflow. The live application uses the same store cards, two-column hierarchy,
semantic palette and receiving/summary structure while separating the real
nonpayable review from the prototype's simulated payment. Cart records currently
do not carry product media; genuine absent media uses a neutral icon, never a
prototype photo. No claim of pixel identity or implementation of all preview
screens is made.

## Environment recovery

Initial full runs passed 479 checks but timed out creating Elasticsearch indices;
the focused search test passed. The browser run also stopped on index creation.
Elasticsearch logs confirmed 90% disk high-watermark pressure prevented test shard
allocation. Removed only the regenerable Frontend/.next/cache (about 767 MB),
leaving source, credentials, service volumes and disk safeguards unchanged. Disk
usage fell to 88%; the complete backend suite then passed 480 checks in 44.08s.
The application containers were paused for verification and must be restored
after browser checks; their existing images are not a deployment of this change.

## Final validation

- Full backend verification: **480 passed** after disk recovery.
- Final production build: passed, including TypeScript.
- Final browser suite: **22 passed** in 1.8 minutes. Includes quantity persistence,
  stale-revision rejection, outage recovery, hidden internal identifiers, guest
  sign-in carryover and merchant fulfilment.
- Actual desktop/mobile review screenshots and desktop dark cart screenshot
  inspected. Viewports 320, 390 and 1440 have no horizontal overflow.
- Lint baseline unchanged: four existing errors and one warning; no new findings.
- Ruff F for changed backend files, tracker, whitespace, ignored-environment and
  source-hash checks pass. Changes have not been committed or pushed.

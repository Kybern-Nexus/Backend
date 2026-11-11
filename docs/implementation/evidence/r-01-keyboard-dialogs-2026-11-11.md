# R-01 keyboard dialog work — 11 November 2026

Status: local keyboard and affected end-to-end acceptance passed. This is not full accessibility or launch acceptance.

Base Backend e81c891, Frontend 060a68a; final Frontend a7531b4. No backend application, schema, secrets,
provider configuration or financial authority was changed.

## Finding and implementation

The custom offer, deal-review and inventory dialogs declared aria-modal but did
not contain keyboard focus. Merchant availability had a separate keyboard loop.
A shared native dialog now provides actual modal/background-inert semantics,
explicit forward/backward Tab wrapping, Escape/backdrop dismissal through each
feature's existing close guard, and focus restoration to a connected opener.
The merchant availability dialog uses the same primitive. Inventory cards scroll
within the viewport. Approved card classes, headings, consent controls, pending-
command guards and explicit financial actions remain the feature's own controls.

Inspected the supplied conversation-ui.js reviewDeal modal and merchant-flows.js
patterns. This is an accessibility correction to those existing screens, not a
new product flow or permission to copy prototype financial success states.

## Attempt history

- Production webpack build, TypeScript and focused lint passed on the shared
  dialog/Tab-loop application source. The latest test-file additions require
  the successful final keyboard rerun recorded below.
- Initial native-modal-only checks failed all three cases when Tab could leave
  the last control. Native inertness alone did not satisfy the containment
  assertion. Explicit Tab wrapping was implemented; assertions were preserved.
- The subsequent browser run: 2 passed, 1 failed in 36.7s. Offer/deal focus,
  inertness, Escape and return-focus passed. Merchant/inventory basic containment
  and dismissal progressed, but the stock recovery test stopped because the
  required Reason field was empty, before any movement request was issued.
- The test now checks that validation sends no request, fills the required
  reason, then retains the original committed-response-loss, protected Escape/
  backdrop, same-command retry and exact single stock increment assertions.
- Offer cases now cover 320px, 390px and 1440px, including panel overflow and
  optional public synthetic screenshots. Final keyboard results are below.
- An earlier browser-validation command was canceled before execution. No new
  passing result, full-suite claim or push is inferred from that cancellation.

## Final local keyboard checks

The resumed production-backed keyboard phase passed **5 tests in 34.3s** with
Chromium: offer at 320px/390px/1440px, real deal review without implicit
acceptance, merchant availability, and uncertain stock-response recovery.
The pending movement survives Escape/backdrop interaction; retry uses the same
command, and authoritative stock increases exactly once. Required reason
validation is explicitly exercised before any movement is sent. The 320px public
synthetic screenshot was visually inspected: card content fits and the focus
ring is visible. No acceptance assertion was removed or weakened.

Command: `MARTSPLAZA_BROWSER_INTEGRATION=1 MARTSPLAZA_BROWSER_KEYBOARD=1` with
`SITE_ORIGIN=http://127.0.0.1:3011`, `SITE_INDEXING_ENABLED=true` and
`PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium`, then
`npx --no-install playwright test --config playwright.config.ts`. Optional
`MARTSPLAZA_BROWSER_EVIDENCE_DIR` writes only synthetic public screenshots. This
uses the existing opt-in real-API harness with both checkouts and local services.

Affected ordered/guest/responsive results are recorded below when complete.
The Backend application remains exactly e81c891, so its previously recorded
1,242 backend/broker checks are retained historical evidence, not a new run.
No provider or financial authority was changed.

Human screen-reader, physical-device, actual-model, provider and production
acceptance remain separate R-01 gates after local keyboard checks pass.

## Ordered-suite fixture correction

The first broad run stopped at gallery setup: 24 passed, one failed, eight did
not run. The actual login page showed the real account sign-in budget's 429.
The ordered fixture repeatedly logged the same synthetic merchant in; no
production budget, retry delay or rate-limit assertion was changed. Gallery
setup now reuses the genuine authenticated merchant cookies from the preceding
owner session, matching the existing pattern used by later non-authentication
flows. Protected server-side session validation still runs on the seller route.
The real cookie/revocation/budget scenarios remain unchanged. The complete
ordered suite is rerun with that fixture correction; its final result is below.

## Final affected ordered regression

The complete prescribed ordered production browser suite passed **33 tests in
6.9m** after reusing the real merchant session for gallery setup. This includes
actual cookie revocation/throttling, store setup, negotiations, explicit deal
acceptance, cart/payment/stock boundaries, strict pickup, returns/refunds/reviews
and invited support/MFA. No production rate limits or login-budget assertions
were relaxed. Guest and responsive final results follow below.

Repository-wide `npm run lint:baseline` reported clean with no allowances,
`npm run type-check` passed route generation and TypeScript, and the production
webpack build passed. Scope remains local acceptance; no live financial or
model provider was contacted.

## Final candidate results

On the final production build: **keyboard 5 passed (34.3s)**, **ordered 33
passed (6.9m)**, **guest 3 passed (37.2s)** and **responsive web quality 4 passed
(56.7s)**, for **45 browser checks**. Responsive web checks cover 320px,
390px and 1440px. Automated axe violations were absent on measured pages;
incomplete/manual checks are retained, not treated as cleared.

Production webpack build, repository-wide clean lint baseline, route generation/
TypeScript, focused formatting/whitespace, functional source hashes and tracker/
coverage checks passed. No migration or backend application change was needed.
R-01 remains in progress for its external and manual acceptance gates.

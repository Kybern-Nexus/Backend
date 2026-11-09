# R-01 storefront availability — 9 November 2026

Base Backend `a590521`, Frontend `019d4ce` (final Frontend `060a68a`), plus the changes committed with this
report. Functional source hashes are in `r-01-availability-source-2026-11-09.json`.
No database schema change or live provider activation is involved.

## Finding and change

The storefront showed “Physical opening hours provided” even when its entire
weekly schedule was closed. It now displays the listed physical open/closed
state in the store's timezone, independently of merchant presence and acceptance
of online orders. Missing/malformed schedules, missing weekdays, invalid dates
and invalid timezones stay unknown with check-before-visiting guidance. Opening
is inclusive; closing is exclusive. Browser refresh is every 30 seconds and on
visibility change. Hydration starts with a stable unknown message rather than
computing conflicting server/browser local times.

The existing approved storefront hero pills and About & Hours schedule are
retained. Inspected source: supplied handoff `prototype/storefront.js`, including
its explicit distinction between presence, opening hours and online orders.
The new state is informational, based on listed hours and browser time. It does
not create a pickup appointment, guarantee physical access, or grant Marts any
sales authority. The owner subsequently chose strict listed-hours pickup; its explicit server
implementation and final acceptance are recorded below.

## Actual checks

All accounts and products are synthetic, using the isolated backend_verify DB,
Redis DB15, local search and production Next.js/Chromium. Database/browser phases
run sequentially. The new browser journey logs in the merchant, saves away/all-
closed/accepting status through the actual API, inspects the storefront and weekly
hours, then submits a guest product offer and requests a real deterministic Marts
offer. It disables automatic sales and confirms evaluation is denied; then it
pauses online orders and verifies that the storefront displays that separately.

- Relevant API/authority/conversation/fulfilment checks: **44 passed, 1 skipped,
  13.26s**. The skipped check requires the separately opted-in broker harness;
  no application assertion was removed. Previous full broker acceptance remains
  the prior source candidate's evidence, not a claim that this selection ran it.
- Pure timezone/open/close/unknown boundary tests: **2 passed**.
- TypeScript, focused ESLint/Prettier, whitespace checks: passed.
- Production webpack build: passed. Initial default-sandbox attempts could not
  parse compiler subprocess output; direct TypeScript showConfig parsed correctly,
  and the permitted execution completed compilation, TypeScript and all routes.
  No tsconfig setting or validation assertion was relaxed.
- Actual guest/store authority journeys: **3 passed in 47.4s**.
- Rendered desktop storefront screenshot inspected: three separate pills show
  “Merchant away,” “Accepting online orders,” “Physical store closed now,” with
  the approved hero hierarchy and no layout overlap. Screenshot was retained
  locally under scratch, without credentials or private conversation content.

The isolated discovery-test attempt stopped at its merchant-location setup,
before the modified storefront assertion: this ordered test depends on a store
created earlier in the main suite. It was not weakened or made to fabricate a
store response. The complete prescribed ordered browser suite was then run.
Its result, responsive web quality and SEO results are recorded below.

## Remaining acceptance

The after-hours policy is resolved and implemented below. Actual physical pickup,
real-device/screen-reader acceptance, actual-model behaviour and external
provider/capacity/security/operations checks remain separate release work.
R-01 stays in progress.

## Owner decision and strict pickup implementation

The owner answered: **“Always restrict pickup to listed opening hours.”** DEC-14
is resolved. This supersedes the earlier pending-policy statements in this
report. No after-hours exception is inferred from chat or merchant presence.

`pickup_hours.py` evaluates the store's current published weekly hours using
server time in Africa/Lagos. It shares a store-row lock through the existing
order transaction, so hours cannot change between checking and recording a
handover. Pickup-code issuance and verification are denied while closed or
unknown; a code's 15-minute lifetime is capped at the same day's closing time.
Rejected outside-hours attempts cannot verify handover, consume a valid code or
start the receipt/release clock. Historical completed commands retain safe
idempotent replay; no new handover is performed by a replay after closing.
Delivery handover and online Marts sales have separate authority.

Merchants edit the actual weekly hours in fulfilment settings. Pickup setup
requires at least one real opening period, without inventing a default physical
schedule. Settings revision plus expected prior hours protect against stale
edits, including hours changed through the store profile. Checkout records the
reviewed schedule and requires usable hours; paid collection always follows the
current published hours. Existing deadlines, cancellation/refund rights and
physical address requirements continue to apply. Existing paid orders without
usable published hours require the merchant to configure them before collection.
No database migration is required.

The buyer sees hours while choosing pickup, reviewing checkout and reading a
paid order. Closed-state actions disappear and direct API calls are denied.
No claim is made that a physical shop was visited in these synthetic tests.

Additional local checks: related receipt/lifecycle/fulfilment **57 passed in
29.59s**; final setup/stale-edit/server-boundary selection **7 passed in 2.74s**
plus the final full candidate results below. Test fixtures now explicitly declare
their synthetic pickup hours. The discovery scenario restores the merchant's
previous schedule after testing a closed store; it no longer leaves unrelated
subsequent pickup scenarios with an intentionally all-closed schedule. Assertions
for denied collection remain intact and have dedicated real-database tests.

## Final strict-policy candidate

Full isolated backend/broker verification on the strict-policy candidate:
**1,242 passed, no skips, 335.80s** using
`DOCKER_HOST=unix:///var/run/docker.sock .venv/bin/python
scripts/run_local_broker_verification.py` with inherited Docker context/TLS
selectors cleared. Production webpack build, TypeScript and focused ESLint/
Prettier/whitespace checks passed. The pinned tzdata dependency already provides
Africa/Lagos on the runtime image. No package, secret or migration was added.

The final ordered browser suite includes an actual paid pickup closed/reopened
journey: UI actions disappear while closed; a direct authenticated/CSRF-valid
code request is denied; reopening permits normal code, bad-code denial and
explicit physical handover. The final suite/guest/responsive/SEO counts are
recorded after completion below. Earlier display-only browser results (33 in
8.1m, web 4 in 1.2m, SEO 2 in 17.5s) are historical and do not substitute for
the strict-policy rerun.

Final strict-policy ordered production browser suite: **33 passed in 5.5m**,
including the direct denied paid pickup code request while closed, restored
opening hours, invalid-code privacy, actual valid handover, refund/review flows
and session/MFA support boundaries. No original checkout, stock, financial or
privacy assertion was removed. MP-03 is locally accepted; MP-07 continues to
retain physical pickup/device/sender acceptance explicitly.

Final affected production browser results after strict pickup implementation:
**guest/store-authority 3 passed (30.3s)**; **web quality 4 passed (49.4s)**
at 320px/390px/1440px; **SEO 2 passed (13.8s)**. Together with the ordered
33, this is 42 passing browser checks. Scope/clock unit checks, TypeScript,
production webpack build, focused lint/format, tracker and coverage checks passed.
Automated accessibility incomplete items and physical-device/provider checks are
not silently cleared by these results.

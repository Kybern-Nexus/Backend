# Real waitlist import and rebate foundation — 7 December 2026

Implemented and locally verified after Backend d514580 / Frontend 3155b66; reviewed
waitlist repository Kybern-Nexus/martsplaza-waitlist at main 81030d4.

Owner-supplied EC2 counts confirm 29 entries, 17 seller/12 buyer, no missing role
or signup date and configured admin secret. Owner explicitly approved both roles
for later merchant eligibility. No live snapshot was downloaded, imported or
changed by the agent; no provider money moved.

Backend: validated volume snapshot → private canonical provenance; repeat-safe
operator dry-run/apply and known original activation linkage; audited links;
correct explicit waiver_due observations, unique rebate liabilities, adverse-update
review and polling compatibility; environment/account-scoped merchant status.
Migration c01w20261207 guards rollback when evidence exists.

Waitlist: fail-closed storage and admin configuration; synchronous write exclusion
and atomic fsync/rename; role-interest expansion preserving original date/identity;
signed expiring admin cookie, no URL credentials or raw secret cookie; explicit
new-volume bootstrap. Production social preview assets now use bundled fonts/SVG
instead of an implicit external emoji fetch discovered by the build.

Frontend: existing benefit card now appears in merchant proceeds, with waiver
expiry and pending/review rebate amounts distinct from available money; removed
obsolete “payments unavailable” copy. Merchant-only API authorization is unchanged.

Validation:
- 83 backend benefit/commission/update/poll cases passed; subsequent 5-case targeted
  regression passed with the final private snapshot CLI, exact-money summary and
  canonical liability changes.
- 4 real Chromium desktop/mobile benefit-card checks passed.
- 5 waitlist storage/auth unit checks passed (direct node:test execution); standalone
  production build passed; 10 synthetic HTTP checks passed including admin sessions,
  corrupt-file protection and both social preview images. No live volume accessed.
- Frontend/waitlist TypeScript and focused lint checks passed. Isolated migration
  downgrade/upgrade round trip passed, and tracker/whitespace checks passed.

Commands:
```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_waitlist_reconciliation.py verification/test_merchant_benefits.py verification/test_payluk_commissions.py verification/test_payluk_commission_waiver.py verification/test_payluk_commission_poll.py verification/test_payluk_commission_updates.py --tb=short
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_waitlist_reconciliation.py verification/test_payluk_commissions.py::test_actual_waived_commission_creates_one_due_rebate_without_cash --tb=short
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium node_modules/.bin/playwright test --config playwright.review.config.ts -g 'waiver expiry|unavailable eligibility'
# Waitlist checkout:
npm test
npm run build
npm run test:http
```

Remaining: deploy and preview/import the actual private snapshot; review unknown
activation history and any historical charged sales without rewriting paid terms;
confirm Payluk's company-wallet funding route, implement actual rebate execution
and composite release evidence, then perform provider-backed cash acceptance.
The financial waiver is NOT recorded as complete. See the operator runbook.

Publication validation on 7 December: merged Backend origin/development 1ee1d41
and Frontend origin/development 6810fc5 without discarding the owner's changes.
Preserved the updated payouts layout and added the benefit card within it.
The combined waitlist, commission, release, financial-read, seller-settlement and
order-notification regression passed 119 cases after the merge. Frontend TypeScript,
focused lint and all four desktop/mobile waiver browser checks passed again;
all five waitlist storage/auth unit checks passed again. The first sandboxed
database/browser attempts lacked network access; the permitted reruns passed.
EC2 access is through the existing gated deployment workflow, not a local SSH key.
The private snapshot import still requires the operator runbook after deployment;
these publication checks do not establish a live import or a paid rebate.

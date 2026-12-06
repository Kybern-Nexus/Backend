# Merchant-confirmed packing defaults — 6 December 2026

Implemented and locally verified after Backend 0e50ae4 / Frontend 4351de6.

Removed fabricated 0.5 kg-per-unit, fixed box dimensions and arbitrary category
fallbacks. An explicit variant assignment wins. Otherwise only an explicitly
selected merchant default for the same quantity kind and base unit is usable.
The first compatible saved profile is never silently selected. Defaults are
persisted as default_profile_ids in existing settings JSON; old settings read an
empty default list, so no schema migration is required for this change.

Known mass units must have exact content conversion to kg, with packaging tare
separate: 10 kg plus a 0.05 kg bag quotes 10.050 kg. Counted items and liquids still
need merchant-confirmed content weights and physical pack dimensions. Unsupported
shipping categories are rejected instead of replaced with the first provider
category. Frozen parcel requests and later partial re-packing retain the same
confirmed profile/category; existing paid plans are never silently rewritten.

The existing merchant shipping screen offers a named default checkbox, clears
conflicting defaults for the same unit, removes defaults when profiles are removed,
and distinguishes an unassigned product with a default from delivery unavailable.
Legacy incorrect mass values are visibly corrected in the form and require review
and save; invalid saved data fails new quotes clearly rather than returning 500.
Profiles remain optional for publishing products and using eligible store pickup,
but delivery requires confirmed packing. Buyers are never asked to wait mid-order
for a merchant to improvise measurements. Bulk variant assignment remains available.

Validation: 67 backend checks passed across packing, contacts, carrier receipt and
tracking; 6 Chromium desktop/mobile shipping-settings checks passed; TypeScript,
focused ESLint/Ruff, whitespace and tracker checks passed. Regression coverage
includes actual frozen quote profile/category, explicit assignment overriding a
default, no unconfirmed fallback, legacy underweight rejection, category rejection,
custom measured quantities, unique defaults and clearing/removing defaults. The
rounding-only test uses a volume base unit because variable kg-per-kg declarations
are now correctly rejected, while its rounding/value assertions remain intact.

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_shipping_packing.py verification/test_shipping_contacts.py verification/test_carrier_delivery_receipt.py verification/test_shipping_tracking.py --tb=short
node_modules/.bin/tsc --noEmit --incremental false
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium node_modules/.bin/playwright test --config playwright.controls.config.ts e2e/shipping-packing.spec.ts
```

No real quote charge, new label, refund, payout or release was executed for this
packing validation. Deploy backend and frontend together and have merchants review
and save their physical profiles/defaults. Stores previously relying on invented
parcels must configure real packing before new delivery checkout succeeds. Existing
paid orders keep their immutable plans and fixed buyer fees; incorrect old plans
require internal reconciliation rather than charging the buyer again.

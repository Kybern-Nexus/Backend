# Carrier delivery review implementation — 6 December 2026

Status: implemented and locally verified. No deployed/provider-origin
acceptance is claimed by this record.

Owner approved courier delivery → buyer notification → explicit receipt/dispute,
with seller-initiated Payluk notification/24-hour silence handling and no local
clock. See ../../commerce/carrier-delivery-receipt-policy.md.

Implementation separates carrier_delivered from handover_verified; adds immutable
paid item scope and lifecycle sequencing, receipt/review database guard migration,
buyer receipt and dispute integration, notification outbox, and buyer/merchant copy.
Other incoming-review packing/default issues are outside this policy change.

Validation:

- 87 backend checks passed across carrier delivery/collection, receipt confirmation,
  guarded item release, purchase reviews and order notifications (156.07 seconds).
- A final 17-check PostgreSQL run (the three new scenarios plus purchase-review
  regressions) passed after extending the new cases
  to exercise review eligibility before receipt and actual guarded negative review
  creation during an open dispute, independently of release. They cover all-parcel delivery, positive sequence/exact item scope,
  idempotent notification/event creation, no local release deadline/cap after four
  days, explicit idempotent buyer receipt, and disputed quantities remaining held.
- Isolated migration upgrade/downgrade/upgrade passed; both migration-created
  constraint names and model-created names are handled. Existing receipt scope,
  ownership, monotonicity and review/audit protections remain enforced.
- 10 Chromium desktop/mobile courier UI checks passed, including the new real
  receipt component with synthetic HTTP: no OTP, no deadline, explicit item and
  receipt acknowledgement required, one submit and refreshed confirmation state.
- 41 frontend unit checks passed; TypeScript and focused ESLint/Ruff checks passed.
- Tracker generator/check and diff whitespace checks passed.

Commands:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_carrier_delivery_receipt.py verification/test_courier_pickup.py verification/test_receipt_confirmation.py verification/test_guarded_item_release.py verification/test_purchase_reviews.py verification/test_order_notifications.py --tb=short
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_carrier_delivery_receipt.py verification/test_purchase_reviews.py --tb=short
.venv/bin/python scripts/migrate_fulfilment_verification.py
.venv/bin/python scripts/update_implementation_tracker.py --check
# Frontend (locked dependencies in temporary checkout):
node_modules/.bin/tsc --noEmit --incremental false
XDG_CONFIG_HOME=/tmp/marts-review-xdg npm test
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium node_modules/.bin/playwright test --config playwright.controls.config.ts e2e/courier-collection.spec.ts
```

No production build, deployed notification delivery or real Payluk release was
claimed in this component/API validation. Other reviewed packing/category issues
remain separate work. Git history was not rewritten. Provider-confirmed notice
API, signed real Shipbubble callbacks, rider OTP/POD and physical/live acceptance
remain open. No provider account configuration or financial write was performed.

# Latest tracking merge review — 6 December 2026

Implemented and locally verified; deployed/provider-origin acceptance is separate.

Incoming Backend `39dfa91` adds tracking URL and courier contact response fields.
Incoming Frontend `7ec6d9c` adds per-parcel milestone progress, courier contact links
and external tracking navigation. Both development histories were merged without
rewriting existing commits. The carrier-delivery receipt amendment remains intact.

Review corrections:

- Courier navigation data now validates complete HTTPS URLs (including hostname,
  port, no embedded credentials or control/backslash characters), ordinary phone
  numbers rather than dialling commands, and actual email syntax. Rider phone
  preference and missing-contact fallback remain supported. These are browser
  navigation links, not server-side fetch targets or handover/release evidence.
- Email link recipients are encoded; external tracking omits the referrer.
- Milestones announce current/completed/not-yet-reported progress to assistive
  technology. Courier delivery remains distinct from buyer receipt and money release.

Validation:

- 48 backend checks passed: courier contact validation, booking and carrier-delivery
  receipt/dispute regressions. No live provider HTTP was allowed.
- 10 Chromium desktop/mobile checks passed through the real Orders/review/message
  components and synthetic HTTP, including the new merged tracking/milestone test.
  Earlier carrier-receipt component checks remain in E-T02-018.
- Frontend TypeScript and focused ESLint passed; focused backend Ruff and whitespace
  checks passed. No package or action versions changed.

Commands:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_shipping_contacts.py verification/test_shipping_booking.py verification/test_carrier_delivery_receipt.py --tb=short
node_modules/.bin/tsc --noEmit --incremental false
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium node_modules/.bin/playwright test --config playwright.review.config.ts
```

Deploy migration `t02g20261206` before updated API/workers/frontend. No account
configuration, provider financial transaction or production acceptance was performed.
Remaining: Payluk notification-first claim API; signed Shipbubble callbacks, rider
code/POD confirmation and physical/live acceptance; earlier packing/default weight
and profile review findings. This merge does not claim those are completed.

# T-02 provider-independent fulfilment evidence

Recorded 2026-10-27. Based on Backend `89a496c` / Frontend `afbed0f`;
exact reviewed source hashes are in `t-02-fulfilment-source-snapshot.json`.
This records local implementation, not live-provider launch acceptance.

## Delivered scope

- Atomic confirmed payment → immutable paid-item fulfilment and frozen original
  promise; rollback/conservation, order-lock concurrency and recovery gates.
- Owned merchant queue/detail, explicit packing and seller-reported dispatch;
  buyer timeline with public order reference and meaningful product/store names.
- Durable pickup-ready notice; explicit buyer acknowledgement starts seven-day
  collection clock; final-48-hour in-app reminder and visible deadline.
- Merchant deadline proposals, buyer accept/decline, expired proposal replacement,
  immutable original promise, no automatic extension.
- Overdue buyer preparation cancellation / merchant uncollected cancellation:
  durable refund-execution request and blocked fulfilment, not fabricated refund.
- Buyer-only eight-digit 15-minute handover code, order-bound keyed digest,
  one-minute rotation budget, five-failure/15-minute verification lock, committed
  failed budgets, no plaintext persistence or code leakage through normal DTOs.
- Exact paid-item handover proof, consumed code and three-day confirmation review
  window. Physical receipt does not accept quality or release funds.
- Cookie/CSRF/private-cache boundaries and approved API-backed responsive UI.

Review corrected same-time event ordering with immutable per-order sequences,
post-cancellation decision flags and cross-stage/lifecycle clock regression.

## Verification

Commands run from their respective repositories against fixed synthetic accounts
and isolated PostgreSQL `backend_verify`, Redis, Elasticsearch and RabbitMQ:

```sh
# Backend: 54 passed in 13.52s
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_fulfilment_lifecycle.py verification/test_fulfilment_lifecycle_http.py verification/test_order_fulfilment.py verification/test_telemetry.py -q --tb=short --maxfail=3

# Backend: 701 passed in 143.01s
env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH .venv/bin/python scripts/run_local_broker_verification.py

# Backend: PASS, fresh/empty roundtrip, append-only scope/lifecycle guards,
# populated downgrade refusal, atomic rollback and deliberate parent cleanup
.venv/bin/python scripts/verify_fulfilment_migration.py

# Frontend: production compilation, type checking, prerender and routes passed
NODE_EXTRA_CA_CERTS="$CODEX_PROXY_CERT" npm run build -- --webpack

# Frontend: baseline check passed (4 existing errors / 1 warning unchanged)
npm run lint:baseline

# Frontend: 30 passed in 3.8 minutes
MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e -- --max-failures=1
```

Browser tests use a test-only funding executable excluded from runtime images,
restricted to fixed synthetic accounts in `backend_verify`. No public synthetic
funding/callback endpoint exists. The merchant packs and marks ready through the
real UI/API; the buyer acknowledges notice and requests the private code; invalid
proof must fail before corrected proof establishes physical handover. The test
checks private DTOs, unchanged money-release authority and mobile widths.
The first browser run stopped on an existing product-page assertion that also
matched Next.js's route-announcer alert. The assertion was scoped to `main`; no
application behavior or error checks were disabled. The final rerun is recorded below.

Approved screen references: Frontend `MartsPlaza-design-handoff-2026-10-24`,
`buyer-orders.js`, `merchant-fulfilment.js`, `pickup-ui.js` and semantic card/timeline
styles. Prototype sample states never supply operational/financial authority.

Final browser result: **30 passed in 3.8 minutes**. Visual review of
`/tmp/martsplaza-t02-verified-handover.png` confirms the real timeline, public
order reference, confirmation-review window and no money-release claim.

## Deferred acceptance (explicit)

DEC-06 partial-shipment/collection policy remains open: current proof covers all
paid items in one store order, with exact item links; separate partial codes and
confirmation windows are not claimed. Item-level dispute/refund scope is preserved.
GIGL Akure serviceability/quotes/booking/carrier evidence await provider activation
(DEC-03). E-05 owns evidenced push/email delivery, background reminders and
escalation when readiness is never acknowledged; current clock intentionally
waits for explicit in-app notice evidence. T-05 owns real refund execution and
eligible stock restoration from cancellation requests. T-03/T-04 own confirmation,
disputes and financial release. No local fake success substitutes for these.

Only disposable/verification databases were migrated. Existing application images
were not redeployed. Compose ports and private environment files are untouched.
No live AI, email, gateway, bank or carrier calls were used. Full lint retains its
pre-existing findings; no compiler, authentication or financial checks were disabled.

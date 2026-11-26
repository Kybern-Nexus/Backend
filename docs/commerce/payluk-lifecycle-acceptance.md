# Payluk item 5: lifecycle acceptance

Current review: 26 November 2026. The [meeting record](payluk-meeting-confirmations-2026-11-26.md) closes the supplied capability answers; revised application paths still need implementation/acceptance. Item 5 acceptance is incomplete; earlier reported
staging journeys remain historical observations in the fixed checklist. Application
verification, actual provider API observations and full financial acceptance are
separate evidence. Test/live use the shared runtime with matching configuration and acceptance gates;
the [owner testing guide](payluk-manual-testing.md) uses test credentials.

## Repeatable application suite

Prepare a disposable migrated `backend_verify` PostgreSQL database and dedicated
loopback Redis database 15 as described in [verification setup](../implementation/testing.md).
Then run from Backend:

```sh
.venv/bin/python scripts/run_verification.py --integration --suite payluk-lifecycle
```

The runner refuses this suite without `--integration`, so an accidentally skipped
database run cannot be presented as lifecycle acceptance. It does not create or
migrate databases. Use the documented `TEST_DB_*` and `TEST_REDIS_URL` overrides;
never point it at development or production data. Provider credentials are
replaced with synthetic settings and provider HTTP/email calls are blocked.

| Scenario | Application evidence | Actual provider acceptance still needed |
| --- | --- | --- |
| Customer/quote/escrow binding | `test_payluk_order_bindings.py` | Approved buyer onboarding and real checkout against the same application order |
| Escrow and checkout initiation | `test_payluk_escrows.py`, `test_payluk_sessions.py` | Browser SDK completion, timeout and recovery with Payluk |
| Canonical funding and atomic order/stock/ledger application | `test_payluk_capture_workflow.py`, `test_payluk_application.py`, `test_payluk_payment_races.py` | A real Test Bank collection applied to its bound application order exactly once |
| Duplicate and hostile notifications | `test_payluk_webhooks.py` | Delivery/replay of signed notifications correlated to that same order |
| Missing notifications, adverse states and telemetry | `test_payluk_settlement_poll.py`, `test_payluk_monitoring.py` | Payluk state changes and missing-webhook recovery with recorded canonical responses |
| Refund-wallet and independent withdrawal recovery | `test_buyer_wallet_workflow.py`, `test_refund_buyer_fee.py` | Actual approved refund and bank outcome; wallet credit is not bank receipt |
| Seller-owed shortfall and optional same-store credit | `test_store_credit.py` | Partner-supported refund amounts; store credit is non-cash and not proof of a provider transfer |

The optional store-credit browser scenario requires
`MARTSPLAZA_STORE_CREDIT_BROWSER=1`, a built sibling Frontend, Playwright Chromium
and unused loopback ports 3011/8809. It starts the actual UI and API against the
isolated test database, with synthetic financial responses. It does not prove
Payluk browser/payment acceptance. Report any skipped browser case explicitly.

## Provider-backed execution gates

Existing synthetic Payluk buyer/seller fixtures can be rechecked without creating
customers or payments:

```sh
.venv/bin/python scripts/check_payluk_staging.py --env-file payluk.staging.env
.venv/bin/python scripts/verify_payluk_customers.py --env-file payluk.staging.env
```

Keep the configuration and fixture journal private. Do not add `--create-fixtures`
to a read-only check or rerun old Test Bank transfer commands to obtain a green
result. Unknown financial submissions require canonical lookup, not another POST.

Before a new provider-backed order exercise, resolve the relevant
[acceptance matrix](payluk-provider-acceptance-matrix.md) rows, identify the exact
staging customer/order/attempt and expected fee/stock/ledger outcomes, and retain
a durable submission claim. Use only test keys and synthetic data. Exercise:

1. The approved checkout UI and consent flow through a single bound application
   order and Test Bank collection, recording the original charge correlation.
2. Canonical funding, stock and ledger coordination, duplicate notifications and
   missing-webhook recovery without duplicated financial effects.
3. Receipt/dispute timing and item/quantity holds using confirmed custody rules.
4. Full/partial voluntary and protected refunds, exact retained-fee consent,
   buyer-wallet credit and separately consented bank withdrawal with final bank
   outcome/reversal evidence.
5. Exact per-sale company commission/waiver, seller release and merchant bank
   withdrawal through the existing supported adapters with the approved owner policies and revised financial guards, including actual
   waiver/funding effects and canonical verification.

Record expected versus actual amounts/states, environment, date, revision,
canonical correlation and sanitized evidence for each step. Store raw financial
payloads privately. An accepted intent, a local review hold or successful unit
tests cannot substitute for a provider-confirmed financial outcome.

The historical [Test Bank collection](../implementation/evidence/payluk-test-collection-2026-11-14.json)
proves a standalone staging collection, not the bound application lifecycle above.
The owner-reported verified webhook likewise does not prove all later transitions.
No unsupported release/refund/withdrawal call should be invented to finish item 5.

## Current result

See [18 November evidence](../implementation/evidence/c-02-lifecycle-baseline-2026-11-18.md).
Available application checks and read-only Payluk observations are recorded;
the full browser/provider/bank lifecycle remains pending. Supported item 3 adapters exist; commission/partial-scope limits and
the changed item 2/3 execution paths remain explicit. Retest the changed financial guards;
an earlier reported staging success is not a current complete acceptance run.

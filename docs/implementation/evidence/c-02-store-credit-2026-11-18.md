# C-02 / fixed Payluk item 2 — same-store credit remediation

Revision: Backend base `2984e76` and Frontend base `a7c2d93` plus this change set.
Date: 18 November 2026. All provider facts in these tests are synthetic. No real
bank payment, production escrow release or new financial custody is claimed.

## Delivered

- Exact buyer-owned/CSRF acceptance of a protected refund's verified sub-minimum
  fee shortfall as debt owed by the original seller; amount/policy consent and
  retry idempotency. Cash remains separate and the original journal is unchanged.
- Server-derived same-store balances, explicit cart selection, separate frozen
  goods/credit/cash values, supported cash minimum and pre-credit commission base.
- Atomic order reservations; canonical payment consumption; failure/cancellation
  release; uncertain-result protection and late-capture recovery without stock.
- Verified refund restoration to immutable non-cash grants, exact cumulative
  quantity bounds, duplicate-receipt protection and credit-only refund handling.
- Database conservation and evidence guards, protected downgrade, and retention
  of credit-linked orders/audits. Buyer and merchant summaries explain the split.

## Validation

The combined financial/credit/payment/refund/capture regression passed **312
checks**, including the real-browser journey. The final recovery-focused suite
passed **94 checks**, covering release after a verified recovery refund without
goods allocation. Three final checks passed for the restored-credit API amount,
the precise minimum-payment error, and that recovery-release case. The final
credit/checkout/payment/browser suite passed **69 checks**, including the
deterministic concurrent expiry/cancellation regression against the final schema.
Credit events reference their credit-use parent to avoid an order/credit lock
inversion during expiry cleanup. The browser
harness owns its Node process and rejects occupied test ports so it cannot
silently validate a stale build.

Fresh schema upgrade and empty downgrade to `c03h20261117h` / re-upgrade passed.
Actual private cookie/CSRF routes test acknowledgement, amount changes, ownership
and replay. The Playwright run consumes real FastAPI/SQL responses through the
production Next.js build at 390px and 1440px: accept seller credit, add real
catalog goods, choose credit, review ₦10,000 goods minus ₦200 = ₦9,800 cash, submit
and reserve once, then cancel and recover the credit. Screenshots were inspected;
store/product IDs are excluded from visible review content. This is not a live
Payluk provider lifecycle test.

Reproduction uses the repository's isolated verification database/Redis setup:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q verification/test_store_credit.py
```

Build the sibling Frontend repository first. To include the real-browser case,
set `MARTSPLAZA_STORE_CREDIT_BROWSER=1`; install Chromium and frontend Playwright
dependencies, and leave local test ports 3011 and 8809 free. Override the sibling
checkout path with `MARTSPLAZA_FRONTEND_PATH` if necessary. The test uses only the
isolated database and synthetic sessions, starts/stops its own servers, and
writes screenshots under ignored `var/private/validation`. Provider sockets and
live email are forbidden by verification fixtures.

## Completion boundary

Item 2's supported application/staging implementation now includes the authorized
small-shortfall remedy. It is `implemented`, not production/provider `verified`.
Unaccepted debts and unsupported monetary supplements remain owed and pending;
credit acceptance must not certify wallet/bank cash. Exact monetary supplement
execution, partial/released refunds, fee/finality/custody contracts and actual
provider-backed lifecycle remain explicit item 4/5 gates. Item 3 seller release,
commission collection and withdrawals remains in progress.

### Remote-update merge verification

Merged remote development commits through `505f9a4`, preserving configurable
Compose bind hosts and port defaults. Additional credit, discovery, media and logo
verification returned 66 passed, 1 skipped and 2 Elasticsearch index-creation
failures (`SearchUnavailable`). Repeating the discovery/search group returned
21 passed and 1 remaining Elasticsearch index-creation failure. The shared
Elasticsearch node reported green health and 87% disk usage; the index-creation
timeout remains an environment/search verification limitation, not a passing
search acceptance result. Credit and logo checks in the merged run passed. The
previous final 69-check credit/checkout/payment/browser validation remains the
refund-credit acceptance evidence. No provider financial acceptance is inferred.

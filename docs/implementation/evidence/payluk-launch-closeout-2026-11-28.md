# Payluk launch-core acceptance and refund deferral

Recorded 28 November 2026. Backend base `3e34447`, Frontend base `5114783`,
plus the current released-refund/financing working tree. No new provider financial
write, production migration or deployment was performed for this closeout.

## Accepted owner-reported sandbox evidence

The owner explicitly reports placing an order, paying with Payluk test accounts,
processing store pickup as seller, verifying the handover code, observing proceeds
move from processing to available, then requesting a payout that Payluk reported
as a successful transaction. In a separate clarification the owner confirms that
both Payluk fees and MartsPlaza commission were deducted and there was no waiver.
This is accepted user-verified evidence for the normal non-waived journey. Exact
amounts, deployed revision, order/provider references and independent company
receipt were not supplied. No such values are invented. This report does not
claim actual live bank settlement or a freshly executed refund journey.

The normal happy path must no longer be described as entirely unverified. Local
checks below establish safeguards in the current working tree; they are distinct
from the owner's execution on their deployed revision.

## Fresh automated checks

Backend: **310 passed, zero skipped/failed**, including checkout, payment races,
buyer-confirmed release, orchestration, merchant payouts, actual quote consent,
bank-only eligibility, dispute split contracts, paid cancellations, full refund
wallet credit, independent withdrawal, retained voluntary fees, webhook handling,
commission reconciliation and local waiver accounting.

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_payluk_checkout.py verification/test_payluk_payment_races.py verification/test_payluk_release.py verification/test_release_orchestration.py verification/test_payluk_payout.py verification/test_payluk_payout_quotes.py verification/test_payluk_bank_policy.py verification/test_payluk_dispute_split.py verification/test_paid_cancellations.py verification/test_buyer_wallet_workflow.py verification/test_refund_buyer_fee.py verification/test_payluk_lifecycle_webhooks.py verification/test_payluk_commission_waiver.py verification/test_payluk_commissions.py --tb=short
```

Frontend: **41 passed, zero skipped/failed** using the actual Node test runner,
including Cloudflare session runtime/redirect safety, session transport, backend
URL contracts, media, store hours and SEO contracts.

```sh
XDG_CONFIG_HOME=/tmp/martsplaza-closeout-config npm test
```

The first frontend run could not initialize Miniflare's development registry under
the sandbox's read-only home configuration directory. Re-running with a writable
XDG configuration directory and loopback network permission passed the complete
suite; no assertion was weakened and no runtime application change was needed.

The refund UI's obsolete claim that a provider transfer minimum prevents small
cash top-ups was corrected. The current text preserves the pending debt and
explains that voluntarily accepting same-store credit replaces that cash amount.
Focused component ESLint passed. The desktop/mobile real-component browser suite
was rerun after the copy correction: **30 passed**, no failures.

```sh
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:controls
```

These results supplement E-C02-042's **411 passed / one existing optional browser
skip** financial suite, **30 desktop/mobile browser checks**, both production
builds, type checking, clean lint and application security checks. They are not
added together as unique coverage because some tests overlap. External provider
I/O is blocked in backend verification; HTTP/financial receipts are synthetic.

## Scope decision and remaining acceptance

The owner approved deferring advanced refund policies/work until after launch:
physical-return shortfall financing, conflicting original-source recovery and
legacy company-funded reversal automation. Unsupported cases remain owed and
pending for support/reconciliation; all original cash/fee/consent evidence and
hard financial holds remain authoritative. No historical financial entitlement
or retained-company policy was rewritten by this documentation change.

The current focused remaining checks/work are a current-deployment basic refund
and separate buyer withdrawal, actual eligible waitlist commission cash benefit,
and the seller-requested Payluk notification/24-hour release mapping. The normal
non-waived fee deductions are accepted, but are not an independent company-wallet
receipt. Multi-line/item-isolation and store-credit checkout retain their existing
explicit limits; the advanced-refund deferral does not approve unrelated scope
removal. See the launch summary for exact boundaries. C-02 and release gates are
not marked universally verified from the owner report or the local tests.

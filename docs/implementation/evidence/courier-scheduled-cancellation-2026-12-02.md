# Scheduled courier cancellation — 2 December 2026

Scope: the published Shipbubble future scheduled-label cancellation contract,
executed by the existing durable tracking worker. Backend development working
tree above `e7dae0f`; no external deployment or real provider cancellation performed.

## Implemented

- Final whole-order cancellation authorizes cancellation of original labels only.
  The buyer's cancellation and tracking wake commit together. Ending/expiring a
  seller-response wait also wakes tracking; polling recovers interrupted work.
- Requires verified paid stock/ledger, original owner/store/provider/paid-plan,
  exact canonical read history without collection, and a pickup date strictly
  after today in the configured shipping timezone. Partial cancellations,
  same-day/processed/adverse labels, changed bindings and collection require review.
- A unique per-booking submission fence is committed before the provider POST.
  Lost responses, worker crashes and retries never repeat the cancel write.
  Account rate budgets apply to both cancellation and canonical recovery reads.
- Successful acknowledgment is `waiting`, not completed cancellation. Exact
  canonical cancellation evidence still controls the existing refund hold;
  prior collection remains a hold even after a later canceled snapshot.
- Fixed state/reason aggregate counts appear in the private operator report.
  No new buyer fees, financial release or carrier cost-return assumptions.
- Migration `t02k20261202` retains original label/order/account/submission bindings
  and refuses downgrade with populated cancellation history. No credentials or
  test-only code branch added. Test/live use configured endpoints and credentials.

## Verification

All database checks use isolated real PostgreSQL `backend_verify`; provider calls
use synthetic adapters/HTTP MockTransport. They do not establish actual carrier
acceptance, signed provider callbacks, rider verification or physical movement.

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_courier_cancellation.py verification/test_courier_pickup.py verification/test_courier_collection.py verification/test_shipping_tracking.py verification/test_paid_cancellations.py verification/test_refund_contracts.py --tb=short
```

113 passed. Coverage includes acknowledgment versus canonical finality, timeout,
crash fence recovery, rejected cancellation, no duplicate POST, partial/waiting/
collected/same-day/wrong-account denial, immutable database bindings, published
transport path and strict success-envelope decoding. Existing collection/waybill,
signed tracking, paid-cancellation and refund-contract regressions passed.

Empty Alembic downgrade to `c02c20261126c`, upgrade to head, and scope-index
inspection passed on `backend_verify`. Final `verification/test_courier_cancellation.py`
and `verification/test_paid_cancellations.py`: **42 passed**, including transactional
wake, worker recovery and actual populated migration downgrade refusal. The suites
overlap; totals must not be added. Security Ruff, focused F/I checks and both
repository diff checks passed.

## Rollout and remaining acceptance

Apply migrations through `t02k20261202` before recreating API, worker and dispatcher;
see [the local migration guide](../../commerce/local-provider-migrations.md). This
work was not pushed or deployed by this turn. Original paid amounts remain fixed.

Still pending: actual future-label cancellation and carrier charge-return evidence;
processed/collected/partial-order stop/return reconciliation; rider OTP/recipient
proof; signed provider-origin callback acceptance and current portal URL setup;
physical pickup, waybill and nationwide route acceptance. The prepared provider
questions remain unsent. These limitations do not invalidate the separate
owner-verified Payluk store-pickup payment/payout journey.

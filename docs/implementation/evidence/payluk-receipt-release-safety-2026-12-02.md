# Payluk receipt and legacy-release safety

Recorded 2 December 2026. Backend base `3e34447` plus the saved released-refund,
financing and receipt/release working tree. Frontend base `5114783` plus its prior
uncommitted refund work; this slice changes only backend behavior/documents.
The previous temporary log was lost during the environment restart. The complete
current release-focused suite was rerun rather than assuming that run completed.

## Behavior verified

- A paid Payluk order cannot gain releasable quantity merely because the old
  local three-day deadline elapsed. It uses eligible buyer-confirmed quantity;
  dispute, cancellation, coverage and financial guards remain in force.
- Before the adapter sends buyer confirmation, it independently reads the original
  item's persisted buyer-confirmed quantity and requires full original scope.
  Missing, partial or excessive confirmation prevents any provider confirmation
  or claim call, including old prepared work that reaches the adapter.
- Read-only recovery still requires the exact original completed escrow and seller
  cash credit. It never replays confirmation or calls seller claim. An approval
  from a read still passes the existing current local quantity/financial checks.
- Payluk handover no longer schedules local three-day release-review deadlines.
  Already persisted legacy events are harmless on receipt. Order and receipt
  responses return no obsolete confirmation countdown or started release clock.
  Handover and explicit buyer confirmation remain distinct and available.
- Other providers retain their existing deadline behavior. No historical receipt,
  payout, settlement, principal or company commission record was rewritten.

## Executed checks

**150 passed, no skips or failures**, using real isolated PostgreSQL/Redis and
synthetic provider transport. The suite covers full buyer-confirmed release,
partial/unconfirmed receipt rejection, day-30 fallback rejection, queued legacy
review events, persisted Payluk scope detection, immutable release evidence,
provider recovery, receipt idempotency, fulfilment and supported released refunds.

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_payluk_release.py verification/test_guarded_item_release.py verification/test_release_orchestration.py verification/test_receipt_confirmation.py verification/test_fulfilment_lifecycle.py verification/test_released_wallet_refunds.py --tb=short
```

Application security Ruff, diff checks, tracker generation/check and release-map
validation passed. No new database migration, credential, provider write or
deployment was needed/performed for this slice. Existing c02c migration belongs
to the earlier uncommitted released-refund work, not this guard.

## Provider contract checked again

The official [claim endpoint](https://docs.payluk.ng/api-reference/escrow/claim-funds.md)
was fetched successfully on 2 December. It still describes eligibility measured
from paidAt plus the original delivery window plus one day, and closure as CLAIMED.
It still does not document the adopted seller-request → buyer notification →
24-hour response window's API states/timestamps. The owner has no additional
endpoint instructions. This is a specific API-mapping gap, not a reopening of
accepted meeting capability answers. A claim status or elapsed local clock cannot
substitute for matching money evidence or independent buyer confirmation.

The [prepared clarification](../../commerce/payluk-seller-claim-contract.md)
records exactly what must be mapped. It has not been sent. This slice deliberately
does not claim completion of seller-requested release or create an invented
notification timer. The previously owner-verified normal non-waived sandbox
purchase/pickup/release/payout and commission deductions remain accepted.

## Remaining fixed launch scope

The same three targeted areas remain: current-deployment basic refund/withdrawal
acceptance, actual eligible waitlist cash benefit, and the seller-requested release
API mapping. Advanced refund recovery remains owner-deferred post-launch.
No new numbered checklist item or blanket provider-policy blocker was introduced.
C-02/release gates are not universally verified by these scoped local results.

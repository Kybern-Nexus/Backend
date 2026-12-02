# Multi-item payment contract foundation — 2 December 2026

Backend `681c5d8` plus the multi-item contract working tree. Owner requested
multi-item checkout after launch review and confirmed Payluk's meeting description
of split payments releasing accepted/undisputed items while disputed funds stay
held. The owner has no endpoint path. This evidence records implemented building
blocks, not completed or enabled multi-item payments.

## Implemented and checked

- Frozen two-or-more-line NGN basket plans preserve exact paid amounts, original
  pre-promotion commission bases, the one store delivery charge and its approved
  agreed-price proportional allocation. Internal UUIDs do not enter public titles.
- Original child identity is mapped by unique public ordinal title, exact amount
  and the original seller rather than array ordering. Missing, changed, duplicate,
  cross-beneficiary or prematurely released records cannot create a new mapping.
- Milestone create/read/confirm helpers use the unchanged bounded provider client,
  exact JSON numbers and the same configured test/live paths. No redirects or
  transport retries; response acknowledgments grant no release/cash authority.
- Caller write markers match both the HTTP command and original private manifest.
  Identical public items cannot rebind a claim to another cart. The marker itself
  does not prove a database commit, order ownership or credential/account scope;
  those remain mandatory in the future durable service.
- Reads require the original complete child mapping before HTTP. Typed immutable
  read records reject uncertain states and contradictory release timestamps.
- Whole-parent resolution is rejected if its selected lines differ from all
  still-held children; unrelated held items cannot be silently resolved.
- A real isolated PostgreSQL two-line review/order feeds the planner with no
  payment attempt, stock payment authority or paid state created.

## Verification

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_payluk_basket_plan.py verification/test_payluk_basket_order.py verification/test_payluk_milestone_contract.py verification/test_payluk_sandbox.py --tb=short -rs
```

**69 passed, one skipped**. The skip is the pre-existing browser test requiring
`MARTSPLAZA_PAYLUK_BROWSER=1`; it was not claimed as browser acceptance. PostgreSQL
is `backend_verify`; provider responses are synthetic/MockTransport. No provider
resource, real money, deployed system or frontend change was made. Security Ruff,
new-module F/I/S, tracker/release-map and diff checks passed.

## Current contract and remaining implementation

Current public milestone schema supports seller-paid fees and additional delivery
fees; older installed skill examples saying otherwise are stale. Delivery settles
to the merchant separately at final completion. There is no documented selective
item selector in the current dispute-resolution request; it closes all still-held
milestones. The meeting's exact split-payment route/cash attribution needs mapping.
See [the focused clarification draft](../../commerce/payluk-multi-item-checkout.md).
No message has been sent.

Enabled checkout remains one-line STANDARD. Existing v1 records/flows and owner
acceptance are preserved. Before enabling multi-item payments, finish durable
versioned parent/child provenance, one-payment capture/stock allocation, matching
per-item release and wallet cash evidence, commission/delivery reconciliation,
safe item refunds and actual provider-backed UI/lifecycle acceptance. Do not
convert an in-flight STANDARD record or invent partial funds movements. Store
credit and the seller-requested 24-hour notice path remain separate work.

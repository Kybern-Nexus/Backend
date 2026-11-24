# Payluk review issue 3: actual seller payout fee consent

Baseline: Backend `dff09d9`, Frontend `0de9e35`, plus the working-tree review
fixes for issues 1–3. Recorded 2026-11-24. Source and manual test instructions:
[Seller withdrawal fees](../../commerce/payluk-seller-payout-fees.md).

Implemented durable unexecuted fee quotes, encrypted provider evidence, immutable
bindings, ten-minute/bank-expiry limits, merchant cookie/CSRF ownership and
per-user/IP pacing. Bank amount and provider fee are separate; the ledger
reserves their exact sum only after consent. Repeated confirmation consumes one
quote once. Recovery only reads, and execution reuses the staged intent and
checks the fee again before the executing request. A missing quote or changed
fee cannot fall back to zero. No live financial command was run.

Validation:

- Isolated upgrade, empty downgrade and re-upgrade of migration `t03h20261124a`
  passed after the initial in-progress migration was refreshed. Populated
  downgrade is guarded; quote bindings and accepted fees reject SQL updates.
- Combined payout quote/adapter, canonical release/read evidence, seller
  settlement, payout submission-fence, durable dispatch and release orchestration
  run: **159 passed**. Exact suite:

  ```sh
  PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_payluk_payout_quotes.py verification/test_payluk_payout.py verification/test_payluk_release.py verification/test_payluk_financial_reads.py verification/test_payluk_seller_settlement.py verification/test_payout_execution.py::test_timeout_keeps_processing_then_lookup_succeeds_without_resubmit verification/test_payout_execution.py::test_crash_after_claim_and_empty_lookup_never_repeats_submission verification/test_durable_payout_dispatch.py verification/test_release_orchestration.py --tb=short
  ```

- Final quote/HTTP suite after adding its cookie/CSRF acceptance case:
  **14 passed** (overlaps the combined suite; not 14 additional distinct cases).
  It verifies actual fees, no reservation before consent, duplicate confirmation,
  expiry, bank changes, insufficient gross balance, response-loss recovery,
  ownership, immutable evidence, populated-downgrade refusal, parallel confirmation, fee changes before execution, and one-intent
  execution using the real payout runner and isolated ledger.
- Frontend `npm run type-check`, focused ESLint, and Vinext production build
  passed. The committed dependencies were installed with `npm ci
  --ignore-scripts`; package/lock versions were not changed. Existing Node engine
  warnings and Vinext sourcemap/classification warnings remain; no deployment
  was performed. Browser/provider-backed acceptance is not claimed by these
  build and API tests.
- Changed backend implementation/test Ruff and whitespace checks passed.

The frontend retains the approved merchant payout shell/card styles from the
2026-10-24 design handoff, with real fee review/acknowledgement controls. The
unsafe maximum shortcut is replaced by explicit fee-aware adjustment and a
fresh provider quote; the interface does not promise an unverified maximum.

Review issues 1–3 are fixed within their recorded scope. Next is review issue 4,
financial KYC authority. Broader provider and launch acceptance remains open.

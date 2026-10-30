# T-05 initial readiness slice

Recorded 2026-10-29, after T-04 was committed and pushed to both development
branches (Backend `19939c3`, Frontend `42a314c`). This slice remains local.
The frontend commit hook formatted staged sources; production/browser validation
below includes that formatting plus this new slice.

The authenticated case-detail response now projects return/refund prerequisites
from current mutual/human outcomes and exact case quantities. The approved case
UI consumes that projection for buyer and merchant. It makes no return-delivery,
bank, refund, fund-release or stock-restoration claim. See
[the contract and remaining local work](../../commerce/return-refund-readiness.md).

## Validation

- Isolated actual PostgreSQL/Redis: **35 passed in 21.61s** across
  `verification/test_return_readiness.py`, `verification/test_mutual_resolutions.py`
  and `verification/test_human_dispute_reviews.py`.
- Tests cover three exact-quantity outcomes, no clock/money movement, proposal-only
  rejection, unrelated-case isolation, fresh support requests, human deadline
  boundaries without a worker, pending/accepted reviews after deadline, rejected
  review original-clock behavior, and foreign-user denial.
- Production Next.js webpack build (including TypeScript/static generation):
  **passed**, 36 routes. Changed-source ESLint, TypeScript and Ruff F checks pass.
- Production UI/real API Chromium: **5 passed in 4.0 minutes** using the same
  five-journey grep as E-T04-006. New assertions verify agreed exact quantities,
  no invented return receipt/deadline or bank form, pending refund wording,
  human-review gating and accepted-new-evidence state. Existing ownership,
  CSRF, lost-response/idempotency, unchanged balances and dark/mobile checks pass.

Logs: `/workspace/scratch/t05-readiness-backend.log`, `t05-readiness-build.log`,
`t05-readiness-browser.log`, `t05-readiness-eslint.log`, `t05-readiness-types.log`.
No live provider calls, service data changes, Compose ports or private env edits.
Because the generated build exhausts disk headroom for Elasticsearch, generated
Next output and installed TypeScript files were temporarily copied to RAM-backed
storage with their original paths retained for validation. An initial Node module
resolution problem was corrected before the journeys ran. The installed TypeScript path is restored after validation; generated build output
and temporary RAM files are removed to retain disk headroom. No dependency/lock/
config change is required by the product.

T-05 is in progress. Policy snapshots, immutable return instructions, verified
receipt and three-day seller confirmation/problem handling, secure bank-name
verification, refund intents/reconciliation and settlement/stock effects remain
local work. Actual financial/carrier adapters remain user-deferred.

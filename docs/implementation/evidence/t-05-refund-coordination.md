# T-05 local refund/policy coordination validation

Recorded 2026-10-29. Backend `19939c3` / Frontend `42a314c` plus cumulative
uncommitted T-05 changes. Source hashes are recorded separately in
`t-05-refund-source-snapshot.json`. Historical E-T05-001/002 are retained.

## Verified scope

- Immutable merchant policy versions and purchase snapshots; approved return
  defaults; change-of-mind claim declarations and eligibility; preserved fault
  remedies; buyer policy disclosure at checkout and order detail.
- Buyer-only encrypted bank resolution/explicit confirmation and private masked
  responses, provider-profile isolation and exact funded refund plans.
- Durable submission/recovery fences, reservations, verified bank settlement,
  safe duplicates and stale pending results, conflict quarantine that preserves
  an already confirmed bank credit, quantity retirement and release rebasing.
- Exact source outcomes, merchant stock-assessment contract and reviewed return
  phases. Separate stock jobs cannot undo a confirmed financial settlement.
- Real API-backed policy/refund panels; completed cancellation/revised-price
  labels; unavailable-provider states that cannot claim payment success.

## Results

- Full isolated PostgreSQL, Redis, Elasticsearch and actual local RabbitMQ:
  **1,015 passed in 271.31s**. No skips or failures.
- Final focused refund checks, including four further cases added after that
  full run: **14 passed in 8.88s**. These cover changed bank selection, unrelated
  funding, repeat claim availability and restocking without physical receipt.
- Earlier focused refund/return/human/release coverage: 66 passed; expanded
  return/refund/human set: 28 passed; queue/refund isolation rerun: 24 passed.
- Disposable migration upgrade, empty audit-safe rollback and re-upgrade: passed.
- Final production webpack build, including TypeScript and 36 generated routes:
  passed.
- Five ordered real-API Chromium journeys: **5 passed in 3.1 minutes**, including
  approved policy defaults, unchanged seller-fault shipping reassurance, truthful
  unavailable financial integration, refund ownership/privacy and CSRF denial.
  Bank submission/stock assessment with an active synthetic financial adapter
  still needs its dedicated UI acceptance journey.
- Source hashes, Ruff F, changed-source ESLint, whitespace and tracker checks pass.
  Installed dependency directories were restored; temporary RAM/build artifacts
  were removed after validation. The filesystem remains near Elasticsearch
  watermark, so further index-creation tests may again need artifact headroom.

The first broad run had 1,004 passes, six failures and five skipped broker
checks. Eight orphan refund events and four deadlines from earlier synthetic
runs referenced deleted verification orders/operations; they were removed only
from `backend_verify` after proving the referenced operations no longer existed.
The current scoped fixture cleanup covers their lifecycle. Search index creation
also hit the filesystem watermark. Generated artifacts and installed description/
TypeScript data were temporarily relocated into RAM, preserving original module
paths. No production data, Elasticsearch thresholds or runtime provider
configuration was changed. The clean full broker run above followed those fixes.

An added funding test initially failed because its helper returned `(plan,
quote)`; correcting its unpacking restored the intended assertion, which still
requires unrelated-item funding to be rejected. Browser validation also found
the new shipping selector's label included option text when selecting by label;
the component was fixed with a separate explicit label, without weakening the
original test assertion.

Commands use `scripts/run_local_broker_verification.py`, isolated-environment
pytest, `scripts/verify_return_migration.py`, `npm run build -- --webpack` with
the session CA, and the five ordered real-API journeys documented in E-T05-002.
Logs: `/workspace/scratch/t05bc-full-broker.log`, `t05bc-final-refund-tests.log`,
`t05bc-migration.log`, `t05bc-final-ui-build.log`, `t05bc-final-browser.log`.

## Acceptance boundaries

This evidence establishes the described local slice. T-05 remains in progress.
The concrete remaining local work is listed in
[`refund-coordination.md`](../../commerce/refund-coordination.md), including
refund/dispatch quantity fencing, quarantined-operation recovery and full bank/
stock browser acceptance. The current browser journey deliberately keeps live
financial adapters unavailable; it cannot prove a real bank transfer.

Payluk/GIGL activation and accepted provider evidence, fee/finality contracts,
production credentials and real staff authority remain separate deferrals.

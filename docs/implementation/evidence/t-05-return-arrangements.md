# T-05 return arrangements and receipt-window validation

Recorded 2026-10-29. Backend `19939c3` / Frontend `42a314c` plus local T-05.
This supersedes the initial readiness-only scope, not its historical evidence.

Private seller-paid return instructions, explicit buyer acceptance, exact named
quantities, safe command replay, recipient receipt/problem responses, guarded
internal carrier evidence and original three-day deadline handling are implemented.
The accepted physical receipt survives later same-scope human review without
requiring a duplicate parcel. Review still blocks any financial eligibility.
See [the contract and remaining scope](../../commerce/return-arrangements.md).

## Verification

- Focused actual database integration: **97 passed in 72.77s** across return,
  readiness, mutual/human resolution, receipt confirmation and release orchestration.
- Return-specific tests include concurrency, encrypted instruction/note storage,
  unauthorized actors, strict buyer acknowledgement, stale terms, unchanged
  proceeds, immutable/database quantity guards, original-clock and late-worker
  behavior, same-command retry and no second parcel after later human review.
- Disposable migration upgrade, scope/audit triggers, empty rollback and upgrade:
  **passed** (`scripts/verify_return_migration.py`). The isolated verification
  database was also upgraded; no developer/live database was targeted.
- Production webpack build including TypeScript and static generation: **passed**,
  36 routes. Changed-source ESLint and Ruff F checks pass.
- Final production UI + real API Chromium: **5 passed in 2.4 minutes**. New
  assertions cover exact instructions, buyer acknowledgement, identical acceptance
  retry after deliberately losing its committed response, no invented deadline,
  buyer/CSRF denial, synthetic trusted delivery and original 72-hour window,
  explicit seller receipt, pending refund state and unchanged balances. Existing
  private evidence, human review, cancellation, dark/mobile and no-ID checks pass.
  Final UI also handles a problem option expiring during editing and lists only
  currently return-required goods for a mixed-outcome case.
- Full isolated backend + local RabbitMQ: **1,005 passed in 293.66s**. This
  includes actual Elasticsearch discovery/rebuild checks and broker execution;
  no skipped or failed checks remain in this final run.
- Source SHA-256 match (19 files), whitespace and tracker validation: passed.
  Source is pinned in `t-05-returns-source-snapshot.json`.

Test accounts, trusted proof/financial facts and human authority are synthetic,
scoped to the isolated database/processes. No runtime staff/carrier grant, bank
credit, model/mail/provider call or stock effect is fabricated. Original private
env and Compose ports are untouched. To keep Elasticsearch disk headroom,
production build, installed TypeScript and vendored API-description JSON files
temporarily use RAM-backed storage;
installed dependency paths are restored and temporary build output removed after
validation. No product code depends on this validation setup. A final browser attempt hit
Elasticsearch's disk watermark during test-index creation; no further bytecode
caches remained to clear, so vendored API-description JSON was also temporarily
relocated with its original lookup path retained. Disk thresholds and service
data were unchanged.

Validation commands: the focused isolated pytest set covers
`test_returns`, `test_return_readiness`, `test_mutual_resolutions`,
`test_human_dispute_reviews`, `test_receipt_confirmation` and
`test_release_orchestration`; production uses `npm run build -- --webpack` with
the session CA; browser uses the five-journey grep documented in E-T05-001;
full backend/broker uses `scripts/run_local_broker_verification.py` against the
explicit local Docker socket and isolated `martsplaza_verify` RabbitMQ vhost.
Local logs: `/workspace/scratch/t05-returns-final-regression.log`,
`t05-returns-migration.log`, `t05-returns-final-build.log`,
`t05-returns-final-browser.log`, `t05-returns-final-backend.log`.

## Explicitly unfinished

T-05 remains in progress: merchant policy/food/change-of-mind snapshots; exact
refund instruction/fees/commission allocation; secure bank name confirmation;
provider-independent refund intents/reconciliation; verified financial settlement
and eligible stock outcomes; changed accepted return scope and seller-problem
resolution. Actual providers and E-04/E-05 acceptance remain separate dependencies.
An unanswered return window records its satisfied condition; automatic refund
instruction/payment must still be implemented and verified in the next slice.

## Workspace capacity note

Installed dependency paths are restored and temporary RAM/build output is removed.
The cloud filesystem remains near Elasticsearch’s low-disk watermark; subsequent
index-creation validation may require additional headroom. The passing final
suite ran with temporary artifact relocation. No threshold or application data
was changed to force acceptance. Git objects were repacked with unreachable
objects retained; only unused musl binaries and regenerable caches were removed.

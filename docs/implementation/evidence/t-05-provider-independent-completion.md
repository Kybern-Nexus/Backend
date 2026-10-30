# T-05 provider-independent completion evidence

Recorded 2026-10-30 against Backend `19939c3` / Frontend `42a314c` plus the local
cumulative T-05 implementation. Final source SHA-256 is attached separately;
E-T05-001/002/003 remain historical records.

## Scope

See [the completed contract and activation gates](../../commerce/t05-provider-independent-completion.md).
The four remaining local areas are implemented: physical refund/handover
serialization and SQL packing guards; verified, auditable refund recovery;
settled buyer/merchant order classification; and the active synthetic bank/stock
browser flow through real APIs.

The recovery authority defaults to denied. There is no public bank-credit,
staff-role, finality or fixture activation bypass. Test finance is restricted to
the `backend_verify` database/test environment and excluded from Docker runtime.

## Verification

- Full isolated backend, real PostgreSQL/Redis/Elasticsearch and local RabbitMQ:
  **1,045 passed in 278.49s**, with no skips/failures.
- Final refund/review/policy/return-remedy set: **45 passed in 41.63s**.
  This covers the last migration's distinction between bounded lookups and final
  verified credit, fresh human return-problem decisions, replacement phases and
  waivers without fabricated receipt evidence.
- Revised-deal/refund/signed-funding regressions after browser discovery of an
  inactive cancellation source entering refund calculations: **45 passed in
  34.64s**. The inactive request remains auditable but produces no new quantity
  refund; the browser scenario was retained. A later completion-message review removed stale no-credit/pending text after actual settlement; the final browser assertions check that consistency.
- Final completed-order/paginated-history checks: **2 passed in 4.82s**.
- Earlier expanded cancellation/refund/coverage run: **67 passed**; seven real
  purchase-policy/food tests and a concurrent refund-versus-pickup check passed.
- Disposable full migration-chain upgrade, empty rollback and re-upgrade: passed.
  Populated audit guards remain fail-closed; no developer database was targeted.
- Production webpack build with TypeScript/static generation: passed, 36 routes.
- Deadline, lifecycle, cancellation and refund integration: **72 passed**; the
  separate settled-cancellation automatic stock check passed and is included
  in the final full run.
- Final real-API browser result: **5 passed in 2.9m**, including bank confirmation, refund settlement, accurate completion messages and inspected stock restoration.

The final full run includes the finality/source/pagination refinements, deadline-cancellation repair and exact one-time automatic stock restoration. Earlier focused runs are retained as development evidence, not substituted for the final full result.
The only assertion corrected in the new remedy test was a waiver incorrectly
being treated as physical receipt: the final test instead verifies eligible
refund, no return requirement, and no fabricated completed-return item.

Log paths: `/workspace/scratch/t05-final-full-broker.log`,
`t05-completion-final-targeted.log`, `t05-completion-source-regression.log`,
`t05-completion-status.log`, `t05-completion-policy.log`,
`t05-completion-race.log`, `t05-final-migration.log`,
`t05-completion-build.log`, `t05-final-browser.log`.

Validation uses the dedicated verification DB/Redis/broker namespace and synthetic
participants. Build/dependency data temporarily uses RAM to preserve default
Elasticsearch disk thresholds. Installed dependencies were restored after browser
validation; no Compose ports, credentials or service data are changed.

## Launch acceptance still pending

Actual Payluk bank/custody/refund/fee/finality contracts, authenticated GIGL
return delivery, real E-04 staff authorization and E-05 external notification
delivery remain explicit acceptance gates. T-05 can be marked implemented after
local validation, but not verified against live providers.

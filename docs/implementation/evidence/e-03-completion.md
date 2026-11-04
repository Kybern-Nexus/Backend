# E-03 provider-independent completion evidence

Recorded 2026-11-04. Baseline Backend `6ac2712` / Frontend `bc831ed` plus cumulative E-03 source, identified in the attached SHA-256 snapshot. This supersedes the unfinished local-work lists in the catalog progress note.

## Delivered scope

See [the workspace contract](../../merchant/workspace.md). The approved merchant-dashboard structure is retained, with real owner-only catalog/operations reads replacing counts from truncated product/order pages. Catalog health and exact stock attention cover the whole store; sales use canonical paid ledger merchandise and store-local calendar days. Gross goods, agreements, held proceeds, available proceeds and processing payouts have distinct labels and authorities.

The workspace integrates fulfilment queues, order deadline links, accepted extensions, pickup preparation/collection clocks, overdue attention, pending named seller reviews, Marts-assigned negotiations, recent agreements, stock, merchant presence, proceeds and payout-readiness/history navigation. Missing/failed reads remain unavailable. A badge never authorizes a payout; provider availability and bank/identity verification are not fabricated. Existing guarded domain screens retain mutation authority. No schema migration or Compose port change is introduced.

## Validation

- Isolated PostgreSQL/Redis integration and relevant commerce regressions: **109 passed in 99.01s**, using `verification/test_merchant_workspace.py`, `test_commerce_ledger.py`, `test_item_disputes.py`, `test_fulfilment_lifecycle.py` and `test_refund_contracts.py`.
- Workspace coverage includes 106 catalog products, exact fractional stock, archive/inactive exclusion, owner/buyer/foreign-owner boundaries, actual cookie/private-cache HTTP responses, invalid reporting periods, unpaid checkout exclusion, funded ledger reporting, verified handover, pending versus accepted extensions, preparation versus collection clocks, named seller-review decisions and settled disputes leaving the queue while gross sales remain intact.
- Telemetry: **13 passed in 2.27s**. The new finite operation names are allowed with telemetry enabled; names, amounts and private response fields do not become trace/metric payloads.
- Real-API production-browser acceptance: **5 passed in 4.3m**. The catalog journey verifies dashboard aggregates, report-period selection, persisted merchant presence and truthful reporting failures. The paid-order/refund journey compares the rendered gross-sales chart and available proceeds with real API values after refund/review activity. Existing conversation, fulfilment, cancellation, refund, stock and review/photo retry assertions remain intact.
- Frontend production webpack build, TypeScript, changed-source ESLint, Prettier and whitespace checks: passed.

API command (from Backend, stdout/stderr redirected to the named local log):

```sh
.venv/bin/python -B - <<'PY'
import os,sys,subprocess
from verification.isolation import isolated_environment
os.environ.update(isolated_environment(os.environ))
os.environ['MARTSPLAZA_INTEGRATION_TESTS']='1'
raise SystemExit(subprocess.call([sys.executable,'-B','-m','pytest','-q','--tb=short','verification/test_merchant_workspace.py','verification/test_commerce_ledger.py','verification/test_item_disputes.py','verification/test_fulfilment_lifecycle.py','verification/test_refund_contracts.py']))
PY
.venv/bin/python -B -m pytest -q --tb=short verification/test_telemetry.py
```

Frontend commands:

```sh
NODE_EXTRA_CA_CERTS="$CODEX_PROXY_CERT" npm run build -- --webpack
node_modules/.bin/eslint e2e/identity.spec.ts components/seller/MerchantDashboard.tsx
node_modules/.bin/tsc --noEmit
node_modules/.bin/prettier --check components/seller/MerchantDashboard.tsx e2e/identity.spec.ts docs/design/approved-ui.md
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e -- --grep 'merchant catalog shares|store conversation survives|merchant declares pickup|paid item cancellation|paid revised price' --max-failures=1
```

Logs: `/workspace/scratch/e03-final-api.log`, `e03-telemetry.log`, `e03-build.log` and `e03-browser-final.log`. Tests use synthetic participants and provider facts, not live financial or delivery calls. This is focused feature/regression acceptance, not a claim of a new full-suite run or production deployment.

## Remaining activation gates

E-03 stays `implemented`, rather than `verified`, because T-03/T-04/T-05 still have external acceptance dependencies. Live Payluk/GIGL onboarding, custody, KYC/bank checks, refunds/payouts, authenticated staff authority (E-04) and external notifications (E-05) remain explicitly deferred under their existing owners/tasks. The dashboard consumes trusted local accounting and preserves unavailable/disabled provider states. These gates are not unfinished independent E-03 application code.

The first browser attempt stopped during search-fixture creation because Elasticsearch hit its local disk watermark. Extra temporary RAM-backed dependency storage restored headroom; the final unchanged application run passed. Search safeguards were not weakened and service data was not deleted. All nine temporary dependency directories were restored and the RAM build removed after validation.

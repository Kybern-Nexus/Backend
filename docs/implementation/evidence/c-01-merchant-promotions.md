# C-01 merchant promotions — 2026-10-26

Builds on Backend d33cec4 and Frontend c352a0b plus the preceding local immutable
financial-review slice (E-C01-013). Current source hashes are captured separately
in c-01-promotion-source-snapshot.json; historical evidence is not rewritten.

Merchant settings now authorize a fixed NGN store discount, product eligibility,
optional time window and opt-in inclusion of negotiated agreements. Buyer consent,
server revision/expiry checks, exact per-item discount allocation and immutable
financial review estimates are wired through the real API and UI. Details and
limits: ../../commerce/merchant-promotions.md.

C-01 remains in progress. This is a nonpayable review, not a funded order, stock
hold, settled commission, live delivery quote or provider integration. Payluk/GIGL
verification and activation remain explicitly deferred by the user. Unknown fees
are never treated as zero. Next work is durable unpaid order/payment command
state, retention and C-02 coordination, followed by actual provider capability
validation and payment-time fee/benefit locking.

The UI uses approved merchant form patterns and checkout summary styles; no
standalone approved promotion design exists. It labels products by name and
consumes actual server-owned settings. No prototype records become authority.

## Verification

- Focused promotion integration: 7 passed.
- Full backend/broker integration: 560 passed in 58.35s.
- Frontend production build: passed (Next.js 16.4.2, webpack).
- Lint baseline: unchanged 4 existing errors and 1 warning; no new findings.
- Disposable promotion migration: fresh/empty roundtrip, populated rollback guard
  and store cascade passed. Single migration head: c01f20261026f.
- Targeted real-service merchant/catalog/fulfilment/promotion browser flows: 4 passed.
- Visual inspection of real merchant settings and checkout screenshots passed;
  320/390/1440px overflow checks passed. Synthetic store names contain a unique
  fixture suffix; the UI reads names, never internal database-ID fallbacks.
- Earlier browser attempts exposed fixture login-budget/amount-format assumptions
  and a selector accessibility issue. Session reuse and the corrected explicit
  accessible label are verified by the focused and final complete runs.
- Final complete real-service browser regression: **26 passed in 2.6 minutes**.
- Financial-term disposable migration remains passing at the new migration head.
- Changed-file Ruff F, whitespace and credential-pattern checks passed; .env,
  .env.compose and Frontend .env.local remain ignored. No secrets were committed.

## Development runtime restoration

The five pre-existing application containers were restored and are healthy; this
restores their existing images, not a deployment of these working-tree changes.
A separate runtime issue was discovered: non-root observability containers could
not read the workspace's bind-mounted public configuration files. Restored
read/traverse permissions only for the 12 tracked public observability files and
their parent directories, then restarted the affected local services. Secret
files and application Compose ports were untouched. No repository content change
or container root-user workaround was needed.

The observability readiness probe now passes for collector, Prometheus, Loki,
Tempo, Alertmanager and Grafana.

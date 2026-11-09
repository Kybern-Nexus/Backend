# R-01 local purchase-source follow-up — 9 November 2026

Candidate: Backend base `c3e08db` plus the changes committed with this report.
Frontend remains `019d4ce`; no frontend, schema, provider or commercial-policy
change is introduced. Exact functional sources are hashed in
`r-01-purchase-source-2026-11-09.json`.

## Finding and result

R01-F08: Marts' default purchase-history source still always reported unknown
although downstream receipt/refund/dispute contracts now exist. The source now
qualifies registered buyer/store history using unique sealed allocation, matched
confirmed payment terms, verified item receipts and resolved refunded quantities.
Fully refunded orders contribute zero. Open cases, partial receipts, uncertain
refunds, recovery, legacy ambiguity and truncated scans remain unknown.

See `../../pricepal/local-purchase-history.md` for exact semantics, deterministic
provenance, order-lock ordering, conservative limits and remaining capacity/model
gates. This is a count port; it does not implement product/size-detail recall or
learning and does not grant new merchant pricing permissions.

## Local evidence

Synthetic loopback PostgreSQL/Redis and isolated RabbitMQ vhost; no real money,
real customer records or live providers. All database suites run sequentially.

- Focused source/consumer/ledger selection: **45 passed in 13.18s**.
- Receipt/refund selection: **31 passed in 16.30s**, including verified full-bank
  refund settlement followed by zero qualifying purchases.
- Final focused source/consumer/guest selection: **23 passed in 11.08s**.
- New real-database checks cover partial/full receipt, stable replay provenance,
  open dispute, wrong store/anonymous actor, bounded truncation, future receipt,
  complete empty account/store history, scoped/unscoped legacy data, and default
  adapter use with merchant-authorized introductory pricing.
- The synthetic-port test now explicitly injects `UNAVAILABLE` for its unknown
  baseline, preserving its original unknown-versus-synthetic comparison. It no
  longer mistakes the now-qualified empty local history for an unavailable port.
- Focused Ruff/format and whitespace checks passed. Coverage/tracker validation
  remains explicit; a passing map does not establish scenario acceptance.

Final full broker-enabled backend suite:
`env -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH
DOCKER_HOST=unix:///var/run/docker.sock .venv/bin/python
scripts/run_local_broker_verification.py`: **1,232 passed, no skips, 435.83s**.
The affected browser result is recorded below. No new migration or frontend
build is required.

## Remaining gates

R-01 remains in progress. Provider custody/refunds/delivery, actual-model quality
and natural customer recall, device/sender acceptance, manual accessibility,
independent security and production operations/capacity remain open. The bounded
source intentionally returns unknown beyond 100 orders/500 items instead of
pretending to provide complete lifetime history. A future incremental aggregate
must preserve exact qualifying evidence, store scope and transaction consistency.

## Final affected browser regression

On Frontend `019d4ce`'s production build with the final Backend source,
`MARTSPLAZA_BROWSER_INTEGRATION=1 MARTSPLAZA_BROWSER_GUEST_CONVERSATIONS=1`
with local site origin, indexing configuration and `/usr/bin/chromium`, running
`npx --no-install playwright test --config playwright.config.ts`: **2 passed
in 38.9s**. Actual guest cart/chat/offers survive existing login and fresh
registration → email verification → buyer role selection. No live model or
provider was called. Both database test phases ran sequentially.

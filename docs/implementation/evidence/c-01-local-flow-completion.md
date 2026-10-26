# C-01 local flow completion — 2026-10-26

The provider-independent C-01 flow is implemented: persistent grouped/guest carts,
merchant fulfilment and promotions, immutable reviewed/private terms, atomic
single-store unpaid submission, own-order search/history/detail, safe cancellation,
independent order revalidation, buyer JSON export and bounded retention.
Contracts, concurrency, authority and manual setup are documented in
[unpaid checkout orders](../../commerce/unpaid-checkout-orders.md).

Only deferred live provider-dependent checkout acceptance remains: verified fee,
tax and custody terms, actual gateway/Payluk activation and GIGL serviceability /
quotes, coupled to C-02 stock/payment coordination. C-02 and T-01–T-05 remain
separate planned modules; their stock, paid order, ledger, fulfilment, refund and
payout work is not silently counted as C-01 completion. Existing 3% commercial
policy, proportional reversal and waitlist rules remain unchanged.

C-01 is `implemented`, not fully launch-verified. Its final paid-checkout evidence
cannot pass against a deferred provider. All local work is complete; do not list
unpaid state or retention as remaining. No paid success, financial zero defaults,
provider quote or reservation is fabricated.

The local schema head is c01h20261026h (unpaid orders c01g plus expiry index c01h). Immutable order terms and guarded lifecycle are
enforced by the database. Review parents cannot be removed while orders reference
them; populated downgrade is refused. Application failure rolls back order and
cart together. Duplicate/concurrent submissions converge; new cart additions are
not removed by a replay. Active/recent records survive bounded cleanup.

The telemetry review also found that promotion writes were not in the enabled
SDK vocabulary. Promotion, submission, cancellation, order validation and
retention now use finite allowlisted signals, verified with real in-memory SDK
exporters and private payload canaries. This fixes the enabled-observability path
rather than relying only on telemetry-disabled integration settings.

Approved handover: source ab5923a176a330c1ee046b9f8a39c5c6b35e8c15, buyer-orders
and checkout layouts. New screens consume actual APIs. Unsupported paid order
steps and sample records are excluded; pending finance is disclosed. Public order
references are deliberately designed customer references, not database IDs.

## Verification

- Full isolated backend/broker regression: **582 passed in 96.59s**.
- Focused unpaid-order + enabled-SDK telemetry checks: **32 passed** (21 order checks and 11 telemetry checks).
- Complete real-service browser regression: **27 passed in 2.7 minutes**.
- Disposable migration rehearsal at c01h: fresh/empty roundtrip, immutable terms,
  lifecycle guards, referenced-review protection, expiry index and populated
  downgrade refusal passed. Isolated database upgraded to c01h; application data
  was not migrated.
- Production build passed. Lint baseline remains four prior errors and one
  warning, with no new findings; full lint is not claimed clean.
- Compose configuration validates, every existing port is preserved and retention
  settings reach API/worker/dispatcher. Ruff F and whitespace checks passed.
- The initial browser run exposed an existing asynchronous negotiation-helper
  race, fixed by waiting for the control. The new outage assertion was scoped to
  main content to exclude Next's route announcer. Real order submission/replay,
  other-store preservation, download, cancellation and search/filter passed.
- Final UI review replaced fixed retention copy with the server-provided cleanup
  date. A final build and targeted non-default-retention browser check validate
  that small copy adjustment separately from the 27-test regression above:
  **8 passed in 1.2 minutes**, with COMMERCE_RETENTION_DAYS=7. The buyer UI
  displays the actual seven-day server date; 320/390/1440px overflow and
  order/detail screenshots were checked.

Exact final source/document hashes are in
`c-01-local-completion-source-snapshot.json`; historical source snapshots are left
unchanged. No provider calls, real model calls or secret commits were performed.

Changes remain local until the next requested commit/push. Existing application
images are restored after isolated validation; this does not deploy the new code.

Development runtime restoration passed: API, frontend, worker, dispatcher,
indexer, PostgreSQL, Redis, RabbitMQ, Elasticsearch, Mailpit and the observability
readiness probe are healthy. This restores existing container images; the local
working-tree implementation has not been deployed or pushed.

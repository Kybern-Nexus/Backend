# T-04 revised prices and formal item disputes evidence

Recorded 2026-10-28 on Backend d12d7b6 / Frontend a842c8f plus local changes.
T-04 remains in progress; aggregate acceptance criteria remain pending.

## Implemented scope

Price-only paid-line proposals and explicit latest-proposal acceptance within the
original cancellation window; immutable target with known fees and original
promotion/commission policy, no fabricated refund execution. Private exact-scope
item complaints, encrypted participant case statements, conversation links,
scoped financial holds or truthful shortfall review, immediate support request
and original 48-hour escalation. Browser drafts and links bind to the selected
case. Existing unpaid checkout cleanup remains a separate preserved module.

## Validation

- Focused cancellation/dispute/revised-price/receipt/release checks: 112 passed.
- Isolated empty migration rollback c → b → a, upgrade a → b → c: passed.
- Final production Next.js webpack build: passed, 36 routes; TypeScript and scoped ESLint pass.
- Complete isolated backend and broker suite after the module split: **925 passed in 185.55s**.
- Final real-API browser journeys: **5 passed in 1.7 minutes**, including catalog,
  store conversation and fulfilment setup; partial cancellation; revised full-line
  price acceptance after committed-response loss; exact disputed balances;
  private merchant reply; unchanged escalation clock; foreign-owner rejection;
  linked case selection and case-specific unsent drafts; dark/mobile layout.
- Changed backend Ruff F checks, full frontend ESLint plus final scoped ESLint,
  TypeScript, whitespace, tracker validation and 36 source hashes: passed.

The browser found a statement label association issue after restoring a draft.
The UI now uses an explicit label and field ID; the same test assertions pass.
Elasticsearch temporarily refused synthetic index allocation during disk pressure.
Only regenerable build output and an unused optional musl compiler binary were
removed (this environment uses glibc); failed allocation was retried after the
cluster reported eligibility. Cluster returned green. No service data, ports,
disk thresholds or private configuration changed. The snapshot records the final
application source; generated dependency/output cleanup is not committed.

The full run exposed accidental replacement of the checkout-cleanup module by
revised-deal logic. Restored the original module and moved revised-price behavior
to `revised_deals.py`; the rerun includes the existing cleanup tests.
No external financial or notification calls are part of this verification.

## Explicit remaining work

Private evidence attachments, mutually accepted case resolutions, staff decisions
and 48-hour review/new-evidence hold, complete authoritative release coverage and
affected-line fulfilment are unfinished local work. Post-dispatch stop/return
policy remains open. T-05 owns verified refund/return/stock outcomes; provider
activation remains user-deferred. Pending support is not an assigned reviewer,
and a commercial refund target is not completed settlement.

# Conditional release orchestration and reconciliation

T-03 remains in progress. These are internal provider-neutral mechanisms, not an
activated Payluk integration, staff console or bank-settlement guarantee.

Release preparation freezes the provider, item, coverage version, cumulative
quantity and incremental proceeds in a durable intent and transactional outbox.
A worker rechecks current eligibility before first submission. Submission is
fenced before I/O. Timeouts use lookup, never a second blind submission; leases,
delayed recovery generations and attempt budgets bound recovery. A missing
adapter leaves durable work waiting for configuration. Both the coverage source
and adapter registry default to unavailable.

Normalized responses are retained before attempted booking. Exact, current
coverage and provider approval are mandatory for item release. Changed coverage,
contradictory events, approval mismatches and booking failures preserve evidence
and hold the work for review. Recording eligible partner proceeds is distinct
from a successful bank withdrawal. Merchant API release status reflects actual
recorded release facts, including partial releases.

Financial review cases bind to an actual payout or release and its store/provider.
The default support authority denies access. E-04 must supply explicit staff
scope; merchant ownership and verified email never confer support authority.
Allowed review actions acknowledge, request or attach evidence, and keep held.
They cannot move money, clear holds, resend payments or declare resolution.
Financial-hold escalation is monotonic and audited. Case revisions and client
nonces prevent stale edits and changed replays.

Statement matching compares normalized operation/outcome snapshots in a closed
**local recording window** against immutable local provider observations. Missing,
changed and unresolved facts are reported using hashed references. A passing
comparison is not confirmation of custody or bank settlement and causes no
financial repair. Statement identity is immutable and idempotent.

## Remaining work

- T-04 supplies complete, current dispute/refund quantity coverage. Default
  coverage is unavailable, so production release remains disabled.
- Payluk activation, authenticated SDK/webhook normalization, lookup guarantees,
  bank/custody statement semantics and signed sandbox acceptance remain deferred.
- E-04 supplies staff authorization and reviewed support screens. No public case
  mutation endpoints have been added.
- Financial corrections require separately authorized immutable economic facts;
  triage or a matching report cannot substitute for those facts.
- Platform commission settlement and real provider reconciliation require the
  partner's verified contracts. No synthetic success path activates them.
- Provider-specific economic repair and bank/custody statement acceptance remain
  pending. Local review can retain and compare facts but cannot authorize repair.

Provider event normalization is serialized across intents, not only within one
order lock. Every approved response must match the frozen item, coverage version,
quantity and amount, including aliases received after booking. A same-operation
alias cannot use completed state to bypass contradiction review; altered facts
remain recorded and impose a financial hold without another ledger transfer.

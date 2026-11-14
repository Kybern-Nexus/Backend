# Guarded Payluk checkout-session dispatch

## Internal staging support

Migration `c02g20261114b` adds one `payluk_session_dispatches` row per durable
order/escrow binding. `dispatch_session` reconstructs the owned binding, validates
the server's frontend return origin, checks order/attempt status and expiry, and
commits a claim before calling the official publishable-key checkout transport.
No secret key is sent to the checkout host. The command digest binds the order
context, credential scope, public key, checkout host and server-owned return URL.

Duplicate/concurrent calls return the recorded state without a second POST.
A successful opaque session is encrypted with dedicated rotating keys and
row/claim/command associated data. Private `read_session` revalidates ownership,
context, command, order status and expiry; it returns an opaque transport value,
not a browser DTO. No session or private input is exported by workflow tracing.

States:

| State | Meaning | Automatic POST retry |
| --- | --- | --- |
| `submitting` | Claim committed; request may be in flight or lost | Never |
| `created` | Known session encrypted; eligible owner may read before expiry | Never; reuse existing session |
| `unknown` | Timeout, ambiguous failure, cancellation/crash recovery | Never; reconcile first |
| `rejected` | Known merchant-inactive rejection | Never; explicit review required |
| `review` | Context changed during request, or incompatible response context | Never |

The reconciliation sweeper marks expired claims `unknown` using the configured
verification lease. This is uncertainty recovery, not proof that no remote session
exists. A late result is retained encrypted for review without promotion. A result
from a different claim cannot overwrite the current claim. A response-storage
failure leaves the original committed claim intact. Do not delete/reset these
rows with SQL or generic job replay to force another POST.

## Observability

Session states and oldest ages join existing Payluk finite-label metrics. Counts
are scoped to test merchant bindings; no buyer/order/reference/token/amount is a
metric label. Monitoring uses five bounded aggregate queries in a read-only
transaction with query timeouts. The existing review alert includes unknown and
rejected sessions; the delayed-work alert covers stuck session submissions.
`payluk.session` measures awaited workflow spans and durations without arguments
or results. Domain outcome remains in the state metrics; workflow completion is
not proof of payment.

## Scope and remaining work

- Internal functions only: **no HTTP initiation endpoint or automatic dispatch
  worker calls them**, and no application payment/order/stock/ledger mutation
  follows. The existing test reconciliation flag gates these internal functions;
  enabling webhook reconciliation does not itself initiate sessions.
- Only the previously implemented single-line, explicit-zero-tax binding scope
  is supported. Multi-item/quantity financial semantics remain unaccepted.
- Provider escrow creation fences and shared budgeting for create/canonical-bind/
  session initiation and default-off budgeted capture checkpoints are implemented
  internally. Financial application/coordinator recovery remains incomplete. See
  [escrow creation scope](payluk-escrow-dispatch.md).
- Uncertain/rejected sessions currently need manual investigation; an audited
  operator resolution workflow is still pending. No unsupported provider session
  lookup or idempotency guarantee is invented.
- No production operation, additional Payluk request or transfer was performed
  for this engineering validation. Synthetic adapters exercise real PostgreSQL.
- Apply migrations through c02h after pulling/rebuilding your local development stack.
  Only isolated verification and disposable databases were upgraded in the cloud.
  Populated dispatch provenance blocks downgrade and binding deletion.

Continue with safe escrow creation/budgeted orchestration and the trusted
capture-to-payment/stock/ledger bridge. Complete provider financial-policy and
approved UI acceptance before enabling application payments.

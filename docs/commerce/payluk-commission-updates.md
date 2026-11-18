# Verified commission updates and financial safety

18 November 2026 — fixed Payluk item 3 remains in progress.

A canonically verified commission notification now enqueues the ID-only
`payluk.commission.update` event in the same transaction that retains the
verification. The existing worker consumes it through the durable PostgreSQL
outbox/inbox contract. The update's original provider resource ID must already
be bound by a commission observation from the sealed paid sale. Unbound resources
are not adopted or assigned to an order automatically.

The handler checks the authenticated, encrypted canonical response again before
using the existing commission receipt reconciler. It performs no additional
Payluk request and initiates no collection, release, transfer or bank withdrawal.
Successful duplicate updates preserve one collection receipt. Adverse or
inconsistent updates preserve evidence and place the original settlement under
financial review; historical collection records are not silently rewritten.

## Decisions are protected before the worker runs

Merchant payout requests and pre-submission checks detect known, unprocessed
commission verifications. Voluntary refund calculations also wait for their own
paid attempt's commission updates. This closes the interval between verification
and background application. Historical received commission is separate from an
amount currently safe to retain in a refund.

A conflicting signed delivery that puts a previously verified resource into
review keeps these protections active. A fresh successful lookup cannot silently
waive that review. An identical retry does not create a new hold or collection.
These safety reads require no provider keys and cannot be disabled by changing
adapter configuration flags.

## Backfill, recovery and evidence

Migration `c03p20261118p` adds an indexed canonical provider resource identity.
The reconciliation sweep repairs historical commission projections in bounded
batches by authenticating their retained canonical records. It does not invent
transaction identities from a reference or alter legacy adverse-settlement
protection. Financial application waits while verified commission identities
remain unprojected. Projection repair commits separately from commercial order
locks.

The periodic sweep also catches verified bound updates whose job delivery was
missed, disabled or interrupted. Candidate lookups use the original provider
resource and indexed observations; a bounded batch processes local evidence.
Concurrent workers use existing commercial locks and immutable observation
uniqueness. Handler failure rolls back financial effects and acknowledgement,
so the existing queue retry/dead-letter path remains available.

Unreadable or mismatched canonical evidence produces an encrypted review
descriptor linked to the original verification and digest. It is never a
collection receipt. The descriptor retains the unavailable source envelope when
present, rather than pretending decryption succeeded. Missing verified digest
metadata enters review and is not retried indefinitely. These observations
prevent a bad update from occupying every subsequent catch-up batch.

## Configuration and remaining scope

Existing staging reconciliation and staging application flags govern production
of/application of update work. A disabled consumer cannot acknowledge and discard
a financial update; re-enabled sweeps can recover known pending records.
Production remains rejected by the staging contract. No new service endpoint,
credential, queue provider or public HTTP financial writer is introduced.

This document covers automatic handling and catch-up of **verified notifications**. Separate [durable commission polling](payluk-commission-polling.md) now refreshes already-bound receipts when a webhook is absent. The explicit
operator [commission lookup](payluk-commission-reconciliation.md) remains
available for a fresh canonical read. Initial
commission routing/discovery, actual seller release, payouts and identity/bank
eligibility still require the supported partner integration. Provider financial
finality and the complete real lifecycle remain fixed items 4 and 5.

# Staging capture application boundary

`api/infrastructure/payluk_application.py` provides an internal, transactional
bridge from the encrypted two-read capture checkpoint to the existing commerce
payment coordinator. There is no HTTP route. With the explicit staging application gate enabled,
verification queues an ID-only `payluk.capture.apply` outbox command.

`PAYLUK_STAGING_APPLY_ENABLED` defaults to false and requires capture verification.
Compose reads `MP_PAYLUK_STAGING_APPLY_ENABLED`, also false by default. Leave it off
on ordinary development installations. This is a staging test capability, not
acceptance of Payluk's financial policies or permission to enable buyer payments.

The bridge locks the owned order/attempt before its checkpoint, verifies current
ownership and account provenance, and requires fresh encrypted evidence. Only an
OPENED/ONGOING escrow can enter the coordinator. Disputed, claimed, completed or
otherwise unavailable custody cannot authorize fulfilment. Both verification and
escrow-read timestamps must be fresh and cannot be in the future.

A deterministic charge-based event key makes coordinator receipt processing
idempotent. The existing coordinator controls stock allocation, commission terms,
late/short-stock recovery, balanced ledger records and shipment creation. A
savepoint ensures downstream failures also roll back when a caller catches the
exception. The caller must commit the enclosing transaction. No provider API,
refund, release, payout or bank transfer is executed by this function.

## Validation and remaining work

The original seven integration cases use synthetic canonical replies against real isolated
PostgreSQL: default-off refusal, successful duplicate application, stale evidence,
three unavailable-custody cases, and ledger-failure rollback. The focused capture,
payment coordination, staging and isolation suite passed 86 checks; subsequent
configuration/isolation checks passed 26 checks.

Still required: application-specific concurrent last-unit/late-funding coverage
and recovery of
recognized funding after account/profile changes. The current boundary requires
current eligibility even on replay; it rejects unavailable profiles for review
rather than bypassing ownership checks. Existing coordinator race/recovery tests
are useful regression evidence, not completion of these adapter-specific cases.
Partner policy/capacity acceptance, paid delivery, multi-item/quantity semantics,
audited reversal resolution and approved checkout UI remain open. No real Payluk
request or financial operation was performed for this change.

## Durable worker application (E-C02-014)

Migration `c02j20261114e` adds retained application decisions, keyed by payment
attempt and bound to the checkpoint generation, credential scope and evidence
digest. Verification and its application command commit together. Duplicate
queue requests return the existing command. The normal transactional inbox
consumer commits payment/stock/ledger effects, the application decision and its
inbox receipt together. A database or ledger failure rolls them all back and uses
the existing bounded outbox retry/dead-letter policy. A disabled worker fails the
command for retry instead of consuming it without applying it.

Decisions are `queued`, `applied`, `recovery` or `review`. The coordinator remains
the authority for financial recovery. Stale, changed or unavailable evidence is
retained for review without allocating stock. Owner unavailability also requires
review; automatic financial recovery using historical account bindings is still
pending. Terminal decisions are not automatically reopened. Dead commands require
the existing audited outbox recovery process; do not create a new payment attempt
or delete audit records to retry. No remote refund is dispatched here.

Application metrics expose only fixed state labels under operation `application`;
review/recovery and delayed queued work alert through the existing Payluk rules.
Populated downgrade is refused and foreign keys retain checkpoint/outbox links.
Run the ordinary database migration to head before starting updated workers. No
normal developer database or running app image was updated in this cloud check.

Validation: 95 focused checks passed, followed by a final 14-case application
suite including disabled-worker retry and merchant-scoped metrics; 585 broad
nonintegration checks passed. Fresh migration/empty roundtrip and existing
populated guards passed, and the new populated application guard passed in the
application suite. Prometheus rule fixtures passed. The first broad run stalled
in the network-restricted sandbox and was stopped; the bounded rerun with network
permission completed in 16.30 seconds. Worker delivery was tested through the real
PostgreSQL transactional consumer, without claiming a fresh live-broker run.

Still pending: adapter-specific simultaneous last-unit/late-payment scenarios,
changed-account financial recovery, operational review/reversal tooling, provider
policy acceptance and the other integration limitations listed above.

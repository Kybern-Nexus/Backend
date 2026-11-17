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
ownership and sealed historical account provenance, and requires fresh encrypted evidence. Only an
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

Current eligibility remains required for fulfilment. Recognized funding after
account changes is retained as financial recovery under E-C02-016 below.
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
retained for review without allocating stock. Account unavailability with an
intact original binding instead produces financial recovery under E-C02-016. Terminal decisions are not automatically reopened. Dead commands require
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

Still pending: operational review/reversal tooling, provider
policy acceptance and the other integration limitations listed above.

## Payment races and late funding (E-C02-015)

Five adapter-specific PostgreSQL cases now cover the Payluk checkpoint, retained
application command, transactional consumer and commerce coordinator together:

- Two distinct funded escrows for the final unit are delivered concurrently. One
  order is paid and allocated; the other retains an open refund-required case.
- Concurrent duplicate command delivery produces one receipt and one allocation.
- Funding after the attempt deadline produces recovery without stock allocation.
- Funding before the deadline, verified afterward, can complete while its order
  remains payable; webhook/read delay does not change authoritative funding time.
- The same timely funding resolves the overdue-payment uncertainty marker if the
  reconciliation job has already run. Pending payments are intentionally not
  expired by the unpaid-order expiry job.

Every journal is sealed and balanced. The losing or late payment has a funding
journal with its full amount in provider-unallocated accounting, no sale
allocation and no assumed refund completion. This is a refund obligation, not a
remote refund API call. Duplicate deliveries preserve the recovery decision.
The competing orders share a buyer and product but have separate attempts,
escrows, charge identifiers and commands. Both worker calls start at a barrier.
No real provider operation was issued; replies and identities are synthetic.
No application change or financial-policy relaxation was needed for these cases.

## Historical account recovery (E-C02-016, 17 November 2026)

A buyer or seller changing their phone/profile, losing verification or becoming
inactive must not make an already-bound funded payment disappear. Workers can now
read only the original sealed escrow/customer identities. The loader validates
merchant/credential scope, ciphertext integrity, order/quote fingerprint, original
buyer ownership, exact amounts, zero-tax restrictions and customer identifiers.
Creation-command provenance is reconstructed from the sealed original terms.
No new customer mapping, escrow, session or payment is created by recovery.

Current profile and eligibility checks remain mandatory for stock allocation.
If those checks fail while funding evidence is valid, the coordinator records the
receipt, balanced funding journal and refund-required obligation atomically. No
stock is consumed and no seller proceeds are allocated. Inactive/unverified or
soft-deleted buyers use the existing `buyer_unavailable` recovery reason; other
profile/binding changes use the internal `binding_profile_changed` reason.
This fixed internal instruction is accepted only for captured Payluk observations
and is not an HTTP field. Normal payment coordination is unchanged by default.

Seller role changes and store ownership changes also prevent fulfilment against
the original deal. Seller/user, customer-binding and store locks keep the current
eligibility/ownership check stable through the application transaction. A changed
provider customer ID, different credential scope or corrupt ciphertext is not
adopted: the command remains an audited review decision without financial
application. A wrong buyer cannot use the historical loader to read another deal.

Historical reads can continue when a profile changes before or during the two
canonical provider reads. Ordinary owned evidence reads, new escrow/session
creation and onboarding still enforce current eligible profiles. Restoring a
profile does not reopen a terminal recovery decision or create another sale.
A ledger failure rolls back the receipt, recovery and audit effects together;
the existing worker retry policy applies. No remote refund/release/payout occurs.

Existing review records created by the previous implementation are not silently
reopened. Assigned staff review/reverification controls and provider refund execution
remain separate work, alongside partner financial/capacity acceptance,
paid-delivery/multi-item/quantity semantics and approved checkout UI. All staging
application gates remain default-off; no normal app image was rebuilt or deployed.

Validation: 172 focused checks and 585 broad nonintegration checks passed. The
focused set includes 26 account recovery/security cases. No provider API call,
remote money movement or application payment enablement was performed.

The final result preserves upstream commits `364b80f` and `adadfbb`; the same
172 focused and 585 broad checks passed after combining them. Only the isolated
verification database was upgraded through upstream migration `c03a20261117a`.
Those checks do not constitute a full identity/media/discovery acceptance review.

Audited staging maintenance re-verification is implemented in E-C02-017; see
[the operator procedure](payluk-reverification.md). It preserves prior evidence,
requires fresh canonical reads and cannot reopen financial recovery or perform
a provider money movement. Assigned staff UI/API and provider refund/reversal
execution remain separate work.

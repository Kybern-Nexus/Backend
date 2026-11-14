# Staging capture application boundary

`api/infrastructure/payluk_application.py` provides an internal, transactional
bridge from the encrypted two-read capture checkpoint to the existing commerce
payment coordinator. There is no HTTP route or automatic worker application.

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

Seven new integration cases use synthetic canonical replies against real isolated
PostgreSQL: default-off refusal, successful duplicate application, stale evidence,
three unavailable-custody cases, and ledger-failure rollback. The focused capture,
payment coordination, staging and isolation suite passed 86 checks; subsequent
configuration/isolation checks passed 26 checks.

Still required: durable application audit and transactional worker delivery,
application-specific concurrent last-unit/late-funding coverage, and recovery of
recognized funding after account/profile changes. The current boundary requires
current eligibility even on replay; it rejects unavailable profiles for review
rather than bypassing ownership checks. Existing coordinator race/recovery tests
are useful regression evidence, not completion of these adapter-specific cases.
Partner policy/capacity acceptance, paid delivery, multi-item/quantity semantics,
audited reversal resolution and approved checkout UI remain open. No real Payluk
request or financial operation was performed for this change.

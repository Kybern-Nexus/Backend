# Payluk staging maintenance re-verification

This implements an audited request for fresh canonical reads, not a manual
payment approval or refund. It is an internal maintenance command, with no HTTP
route or buyer/merchant UI. Access requires the same trusted host/database
operator boundary as `scripts/support_staff.py`; an arbitrary support login or
self-supplied operator name does not grant that host access.

## Gates and defaults

Apply migration `c03d20261117d` before using updated workers. All integration
flags remain off by default. To request a staging review, configure:

- `PAYLUK_STAGING_REVIEW_ENABLED=true` (Compose `MP_` prefix).
- Capture and reconciliation enabled with the existing test keys, merchant scope
  and encryption/profile-binding configuration.
- `PAYLUK_REVIEW_MAX_REVERIFICATIONS=3` by default; allowed range 1–10 per attempt.

No production/live-key operation is accepted. The account-wide API request budget
and ordinary read-attempt limits still apply independently to each fresh cycle.
New review requests are disabled by turning the review gate off. This does not
cancel a request already committed: its immutable audit authorizes completion.
Use the separate capture/application controls to pause worker reads/application.
With application enabled, fresh independently verified funding may proceed through
the existing payment/stock/ledger coordinator. The request itself writes only
maintenance audit and queued work; it never calls the provider or moves funds.

## Operator procedure

Investigate the original review reason and configuration first. Obtain the
internal backend attempt and current capture generation from the existing
maintenance database view/query, scoped to the configured test merchant and the
order being investigated. Do not substitute a provider checkout reference or
wallet/merchant identifier. These internal identifiers are maintenance inputs,
not customer-facing UI labels.

Generate a command UUID once and retain it with the accountable change ticket.
Then run from Backend using the API/worker's staging configuration:

```sh
venv/bin/python scripts/reverify_payluk_capture.py \
  --attempt-id <backend-attempt-uuid> \
  --expected-generation <current-capture-generation-uuid> \
  --command-id <retained-command-uuid> \
  --operator-ref <operator-or-change-ticket-reference> \
  --reason stale_evidence
```

The other permitted reasons are `provider_recovered` and
`investigation_complete`. They explain why fresh verification is requested;
none overrides a provider result. A reused command with identical inputs is an
acknowledgement of the original request. Changed inputs with the same command,
a stale generation, an active verification or exhausted cycle limit are rejected.
On an uncertain database acknowledgement, inspect the result or retry the exact
same command ID and inputs; do not generate another request blindly.

## Evidence and financial boundaries

The request retains the previous generation, encrypted capture evidence/digest,
verification timestamp, delivery reference and prior application state/reason,
generation/event/evidence digest. Canonical read history is not deleted. The new
cycle starts with no verified evidence and must perform the same two budgeted
canonical reads. Only an audit matching the reviewed application's exact prior
state and the new capture generation can supersede that review with queued
application. Failed re-verification can be investigated and requested again,
within the same per-attempt cycle cap; all previous requests remain immutable.

Existing captured/refunded receipts, non-system financial recoveries, already
applied/refund-required attempts and charge conflicts cannot be reopened through
this command. Restoring a profile is not authority to revive a refund obligation.
Wrong merchant/credentials, changed customer identities, corrupt bindings,
closed/disputed custody and mismatched provider amounts still fail normal checks.

Audit snapshots intentionally outlive operational-row cleanup: their identifiers
are retained values, not cascading foreign keys. Database triggers reject audit
updates/deletes, and populated audit downgrade is refused. This is not an audit
purge mechanism. An application-code rollback should retain the compatible audit
table rather than forcing a destructive database downgrade.

## Still pending

An assigned staff review screen/API must use invited staff, current session MFA,
`finance.reconcile`, assignment and self-dealing restrictions; this maintenance
CLI is not that staff feature. Provider-confirmed refund/reversal observation and
execution, releases/settlement, partial/item-level capabilities, paid delivery,
commission/fee/refund policy acceptance and approved checkout UI remain open.
No remote refund, release, transfer or payout is performed by this work.

Validation evidence E-C02-017: 142 focused checks, a final 17-case review recheck,
611 broad nonintegration checks, and fresh/empty migration roundtrip plus
retained-audit guards passed. No live provider request was issued.

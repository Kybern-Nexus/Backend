# Durable budgeted capture checkpoints

## Default-off read workflow

`PAYLUK_STAGING_CAPTURE_ENABLED=false` is a separate gate from webhook intake and
canonical verification. Enabling it requires staging reconciliation, test credentials,
merchant scope, encryption/profile-binding keys, at least two allowed reads and a
feasible snapshot freshness window. The
120-second default maximum age must accommodate the configured request spacing
and two request timeouts. API, worker and dispatcher receive the same settings.
This gate enables reads and evidence only; it never enables buyer checkout or
financial application.

When enabled, canonical verification of `payment.escrow.success` atomically emits
an ID-only `payluk.capture.discover` event. Discovery executes in a separate
transaction, after the verification worker releases its account budget. It matches
the checkout reference, stored merchant scope and buyer customer to an existing
backend-owned attempt/escrow binding. No order is inferred from an amount or
product name. An unavailable profile on a known paid order produces a review
checkpoint instead of silently dropping the notification. Unrelated provider
transactions do not create application orders or checkpoints.

## Durable read phases

`payluk_capture_checkpoints` owns state (`pending`, `reading`, `verified`, `review`),
phase (`escrow`, `payment`), generation, request claim/lease, actual read count,
next due time, delivery/recovery event references and context/credential digests.
Start, phase change, outbox work and recovery deadline are committed atomically.
The worker consumes the ID-only job before any provider I/O.

1. Reserve the shared account budget and commit a read claim. Deferrals persist a
   wake time without spending a read attempt or sleeping under database locks.
2. GET the saved escrow token in the seller customer's scope. Revalidate exact
   identity, ownership, commercial terms, standard state/quantity and requested
   delivery window against creation provenance. Genuine awaiting-payment state
   is retained and checked later, never treated as capture.
3. Encrypt and retain that canonical read, then schedule the buyer phase under a
   separate budget reservation. No one-request/two-read quota shortcut is used.
4. GET the exact checkout reference in the buyer customer's history. Require a
   unique successful escrow debit in NGN, exact amount/fees, matching token,
   applicable party/account fields and authoritative funding time. If the signed
   source supplied a charge ID, the canonical transaction must match it.
5. Validate the pair within the configured freshness window and store encrypted,
   digested `CaptureEvidence`. This is **not** a `TrustedObservation`, payment
   receipt, stock allocation or ledger entry.

## Recovery and provenance

Each canonical result is appended to `payluk_capture_reads`, uniquely keyed by
attempt, generation and phase. Record ID, context, scope, phase/generation,
content digest and UTC fetch timestamp are authenticated encryption inputs.
The final evidence also authenticates its verification time. Metadata tampering
cannot turn old evidence into fresh evidence. Private evidence loading rechecks
ownership, context, both reads, digest and freshness before returning a private
transport object. It never returns raw provider data in a browser DTO.

A stale escrow snapshot starts a new generation; older reads remain retained.
A timeout/cancellation/crash can repeat only a bounded GET. Stale claim responses
cannot overwrite the current generation. Actual reads share the configured
verification attempt limit (default 6); budget deferrals do not consume it. A dead
broker delivery requires review rather than automatic domain replay. Changed
profiles/ownership/context, conflicting charge IDs, malformed or inconsistent
records also stop at review. No automatic review reset or evidence deletion exists.

Migration `c02i20261114d` retains checkpoint/read provenance, restricts parent
binding deletion and refuses populated downgrade. Old encryption keys and audit
records must be retained under the eventual accepted retention policy.

## Signals and validation scope

Capture states/ages join the existing finite-label Payluk metrics; the collector
uses five bounded read-only aggregate queries. Review and delayed-work rules
cover capture. `payluk.capture` spans/durations contain no arguments, result,
customer/escrow identifiers, bank data, price or token labels.

E-C02-012 includes a synthetic signed notification through real PostgreSQL intake,
canonical verification, outbox discovery, durable job consumption and both
capture phases. API responses are synthetic adapters. Tests verify unchanged
order/payment state and absence of payment receipts after capture verification.
Real RabbitMQ/Celery regression checks run on a fresh disposable PostgreSQL
instance and isolated verification vhost/queue names; this validates worker
compatibility, not live provider reads through the broker. An earlier shared-DB
run hit old `catalog.project` rows; delivery assertions were not weakened.

No additional provider request or transfer was made in this engineering slice.
Only isolated verification and disposable databases were migrated. There is no
claim of a real MartsPlaza order paid or a newly completed provider payment test.

## Remaining financial/application bridge

- Convert sufficiently fresh verified evidence into the existing trusted payment
  coordinator under an explicit accepted financial protocol; demonstrate stock,
  ledger and compensation behavior through that bridge.
- Complete audited review/uncertainty resolution, reversals and re-verification.
  Historical/closed-escrow evidence is not automatically authority to fulfil or
  release funds. Do not reset a terminal checkpoint with SQL to force processing.
- Accept commission/waiver/refund/receipt-release, paid-delivery, multi-item and
  partial-quantity semantics and production quota/capacity with Payluk.
- Connect approved consent/onboarding/checkout UI and complete release evidence.
  All existing single-line/zero-delivery/zero-tax staging creation limits remain.

Do not enable capture merely to replay the old unbound lab escrow. Its customers
and payment do not represent a consented application order. When the application
flow is ready, apply c02i and configure `MP_PAYLUK_STAGING_CAPTURE_ENABLED` and
`MP_PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS` in private Compose settings. Leave the
new gate off while the financial/application bridge remains incomplete.

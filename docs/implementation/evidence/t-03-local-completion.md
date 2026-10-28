# T-03 provider-independent implementation completion

2026-10-28. Local uncommitted work on Backend d838b46 / Frontend 7ae4996.
Exact cumulative source hashes: `t-03-completion-source-snapshot.json`.

## Completed follow-up

- Approved merchant proceeds cards and dashboard overview consume real owned
  balances. Payout history includes public references, quoted fees/net, actual
  confirmed return amounts, pagination and review states. Read errors hide stale
  balances/history. Verification and withdrawals stay honestly unavailable.
- Buyer UI confirms exact partial quantities and resets acknowledgment on edits.
  Real API flow confirms 0.25 kg twice for a 0.5 kg paid order, then separately
  records a trusted synthetic release. No acknowledgment fabricates release.
- Payout selection scopes aggregation to store/provider, bounds candidate
  materialization and locks only needed entries. Fragmentation-limit rejection
  rolls back entirely. Reconciliation summaries include financial case holds.
- Original handover clock schedules 24/48-hour reminder jobs. Immutable intents
  contain only still-unconfirmed quantities; completed/blocked/expired windows
  suppress reminders. E-05 delivery is not fabricated.
- Privacy-safe synchronous/asynchronous workflow telemetry, finite backlog/age
  collection in the existing dispatcher, read-only bounded SQL, adaptive freshness
  alerts, financial dashboard and incident runbook are implemented.

## Verification

- Focused payout/receipt/release/reconciliation/telemetry: **131 passed in 81.83s**.
- Receipt/reminder suite after t03g: **32 passed in 13.80s**.
- Final monitoring/telemetry/payout-execution/reconciliation suite: **29 passed in
  10.69s**. Includes actual PostgreSQL monitoring, allocation-prefix/bound rollback,
  scoped aggregation, financial holds and provider outcome behavior.
- Full fresh/empty and populated migration rehearsal through t03g: **passed**;
  reminder backfill and original 72-hour window cross DST correctly, immutable
  reminder/intent/case history resists mutation, populated rollback refuses,
  deliberate parent cleanup and empty roundtrip pass.
- Production Next.js webpack build with TypeScript and 30 routes: **passed**.
- Expanded browser suite: **29 passed**, final case reached partial receipts,
  release, 21 real payout requests, two-page owned history, disabled public payout,
  responsive widths and error rendering; final assertion was too broad and also
  matched Next's route announcer. Narrowed the selector, then reran the affected
  flow and five setup cases: **6 passed in 1.6m**. No application fix was needed
  for that selector issue. An earlier intermediate run was deliberately stopped
  to update assertions that previously expected dashboard placeholder balances.
- Pinned Prometheus `promtool` fixtures: **SUCCESS**, including positive/healthy/
  unconfigured-provider/failed-collector/stale cases and normal/300-second
  collection intervals. Dashboard JSON and rule YAML validated.
- Modified frontend ESLint, new backend Ruff F, whitespace and tracker checks pass.
- The requested final complete backend/broker rerun was **canceled before a result**;
  it is not counted as passed. The focused results above are the current evidence.

Only synthetic local accounts/provider facts were used. No live provider call,
notification delivery, actual bank transfer or production deployment occurred.
Compose ports and private env values remain unchanged.

## Remaining boundaries

See `docs/commerce/t03-provider-independent-completion.md`. Real custody/KYC/bank/
quote/SDK/signature and settlement acceptance remain user-deferred; T-04 supplies
complete dispute/refund quantity coverage; E-04 supplies staff authority; E-05
supplies notification delivery and receipts. Economic corrections and commission
settlement require verified partner authority. Empty adapter/coverage defaults
and public payout gates stay closed. T-03 is locally implemented, not verified
for live financial operation. The subsequent development integration review records
the full-suite rerun and focused Elasticsearch recovery; production/load/alert-routing
acceptance remains pending, not a claim of completed readiness.

Subsequent integration evidence: [development review](development-integration-2026-10-28.md).

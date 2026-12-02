# Actual Shipbubble scheduled-cancellation acceptance — 2 December 2026

Follow-up to E-T02-016. Backend `b8315ad` / Frontend `699454f`, plus the
acceptance-report and canceled-state display working tree. This closes the
**future scheduled whole-order cancellation sandbox check**, not the full
courier-delivery launch gate.

## Environment and execution

Actual Shipbubble sandbox API, test credential only, separate local PostgreSQL
`backend_shipbubble_acceptance`. The original retained scenario was preserved.
The new retained run is `scheduled-cancel-20261202`. Private configuration,
references and encrypted provider responses stay in ignored private files and the
acceptance database. No actual Payluk payment, live funding or physical dispatch.
The local order/payment/stock setup is synthetic; the shipping API calls are real
sandbox calls through the unchanged application services.

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m verification.shipbubble_acceptance init --run scheduled-cancel-20261202
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m verification.shipbubble_acceptance prepare --run scheduled-cancel-20261202
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m verification.shipbubble_acceptance book --run scheduled-cancel-20261202
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m verification.shipbubble_acceptance cancel --run scheduled-cancel-20261202
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m verification.shipbubble_acceptance cancel --run scheduled-cancel-20261202
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m verification.shipbubble_acceptance report --run scheduled-cancel-20261202
```

The CLI's `cancel` command records an idempotent final full-order cancellation,
reads canonical status, calls the production cancellation service and reads again.
Only local pre-I/O HTTP 429 budget denials are paced/retried. Provider cancellation
writes are not retried; the application submission fence controls recovery.

## Observed results

| Check | Actual result |
| --- | --- |
| Fresh quote and booking | Two parcels; total 87,380 kobo (₦873.80), each 43,690 kobo (₦436.90). |
| Parcel manifest | One package per parcel from the retained paid-plan quote. |
| Initial label status | Both submitted / pending. |
| Cancellation | One observed outbound cancellation attempt per label; both independently read as `cancelled`, with verified original bindings. |
| Application cancellation records | Both `confirmed`. |
| Replay | Total outbound cancellation attempts remained **2**; no additional POST. |
| Courier refund prerequisite | `courier_refund_hold=false`; no assertion that a refund was paid or that shipping charges were returned. |
| Waybill | No usable waybill supplied in the observed sandbox booking; physical PDF/download acceptance remains unverified. |
| Signed callbacks | None received in this isolated acceptance DB; no claim of webhook completion. |
| Recipient / Payluk authority | Handover remains unverified; no buyer receipt or money movement was created. |

## Display issue discovered and corrected

The real canceled order originally projected `courier_state=review` and no parcel
history because its eligible fulfilment quantities were now empty. The corrected
read-only projection recognizes canonical canceled/no-prior-collection labels
bound to the original buyer/store/owner/provider/paid plan. It displays `cancelled`,
keeps both original parcels and disables booking/collection. It does not change
packing history, refund entitlement, recipient verification or financial authority.

The merchant and buyer courier cards now say **Courier booking canceled**, retain
parcel status/history, show no waybill link and offer no booking/collection/OTP
operation. Refund processing is explicitly separate. Missing/unverified evidence
or changed bindings retain review behavior. Browser tests use explicit fixtures
for this provider-observed contract, not a live authenticated provider checkout.

## Validation

- Isolated PostgreSQL regression: `verification/test_courier_cancellation.py`,
  `verification/test_courier_pickup.py`, `verification/test_courier_collection.py`:
  **37 passed**. Includes actual API projection through owned merchant routes,
  no duplicate submissions, history/binding checks, waybill access and no release.
- New canceled-state desktop/mobile browser test: **2 passed**.
- Full shared-controls desktop/mobile browser suite: **40 passed**; controlled
  HTTP fixtures, including the new confirmed-cancellation case.
- TypeScript, frontend lint baseline, backend security Ruff, focused F/I and
  both repository diff checks passed. No new migration or configuration needed.

## Still open

Actual shipping-charge refund/fee settlement; processed/collected/partial-order
stop/return handling; real courier waybill/PDF and pickup operations; rider OTP and
recipient proof; signed provider-origin webhooks/current portal setup; physical
and live nationwide route acceptance. None is established by sandbox status changes.

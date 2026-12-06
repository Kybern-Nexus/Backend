# Courier booking, collection and buyer handover

Current policy: [6 December delivery review amendment](carrier-delivery-receipt-policy.md).
Earlier handover-only delivery restrictions and three-day Payluk release guidance
below are historical where they conflict with that amendment.

Updated 2 December 2026 following the owner's dispatch/handover review. MartsPlaza
arranges delivery through Shipbubble; the selected courier physically transports
the parcels. Store pickup remains a distinct merchant-to-buyer flow.

## Implemented stages

| Stage | Evidence / action | What it does not establish |
| --- | --- | --- |
| Packed | Seller checks current paid selections and confirms packing. | Courier booked or parcels collected. |
| Courier booked | The existing paid-plan booking service accepts each current parcel with durable submission fences. | Actual collection, buyer receipt or Payluk release. |
| Collection recorded | Seller explicitly confirms all listed parcels were handed over, or an exact canonical courier lookup establishes that collection started. The actor/source stays explicit. | All parcels collected, buyer handover or receipt acceptance. |
| Carrier progress | Canonical tracking reports confirmation, pickup, transit or delivery for each saved parcel. | Buyer acceptance, product quality or escrow release. |
| Store pickup handover | Buyer-held code verified by the merchant at the store. | Product-quality acceptance or immediate release. |
| Courier doorstep handover | Requires an integrated rider/recipient verification mechanism. | This capability is not implemented by reusing merchant pickup verification. |
| Buyer acceptance / dispute | The existing buyer workflow requires proper handover evidence and explicit receipt facts. | A courier callback alone is never payment release authority. |

The `/ship` merchant action now books only. It no longer constructs a dispatch
command with `handed_to_carrier=true`. Replaying it keeps the original parcel
fences and does not create a physical-collection event or another label.

`/dispatch` remains the compatibility API path for an explicit seller-reported
collection action. It requires complete current paid-plan parcel bindings, the
original store/owner/provider scope, current packing and explicit handover consent.
Courier names and tracking references come from saved bookings, not merchant input.
Repeated confirmation preserves its original event metadata and creates no second
event. Unknown/review/partial or changed-scope bookings cannot authorize collection.

The existing `dispatched` database stage means collection has been recorded or
has started according to verified courier tracking. Its timeline distinguishes
`merchant_reported` from `carrier_reported`. A canonical picked-up, in-transit or
delivered snapshot can start collection without the seller staying online. It
must match the immutable original booking/reference/addresses/charge, the accepted
read must still be current, and all required current labels/packing must match.
Pending, confirmed, unknown or mismatched snapshots cannot do this. One immutable
collection event and notification are recorded; replay does not duplicate them.
The time is when the application observed the evidence, not an invented exact
physical pickup time. Per-parcel statuses remain separate: one pickup does not
mean every parcel was collected, and no carrier status establishes buyer receipt.

Canonical reads commit before the order-level reconciliation. Existing tracking
leases, retries and polling recover an interrupted read/bridge without resubmitting
a booking. Standalone labels do not mutate paid orders. If paid scope changed or
refund work is already pending, physical collection requires reconciliation and
an existing financial-review case rather than automatic handover or money effects.

## Buyer and seller UI

The inspected approved `merchant-fulfilment.js` card, semantic form, acknowledgment
and timeline patterns are retained. Merchant details first offer **Book MartsPlaza
courier**. After all required bookings are known, they offer **Confirm courier
collection** with the physical-handover checkbox. Free-text courier/tracking fields
are removed for this flow; the API derives them from the bound parcels.

Buyer and merchant timelines show booking state and each parcel's courier status
and actual courier tracking code when assigned. Public parcel numbers and names
are used; raw booking IDs are not displayed. The seller collection record and
carrier-reported progress have separate descriptions.

Delivery orders no longer expose buyer code issuance or merchant doorstep-code
verification, even if an old client calls the routes or sends stale action flags.
The backend rejects these operations and the frontend hides the pickup controls
for delivery. Existing historical handovers and receipts are not deleted.
Store-pickup code issuance, validation, expiry, attempts and listed-opening-hours
rules remain intact. This change is not a completed courier delivery-proof feature.

## Remaining last-mile integration decisions/work

1. Confirm Shipbubble/courier OTP and proof-of-delivery capabilities: who verifies
   the code, whether an external MartsPlaza code is supported, whether a provider
   code can be surfaced to the buyer, and which couriers support that contract.
2. If the provider cannot verify it, design an explicit shipment-scoped courier
   access/verification flow. Do not expose buyer codes to merchants, delivery notes
   or printed waybills; do not treat an unauthenticated public link as courier identity.
3. Complete recipient/delivery proof for partial collections and final delivery;
   current canonical pickup binding starts collection, not buyer handover.
4. Validate actual courier waybill/manifest operations during physical acceptance.
   The implemented owned document route and manifest are described below. No rider
   OTP field or undocumented provider operation is invented.
5. Scheduled whole-order cancellation has now passed actual sandbox checks
   (E-T02-017); reconcile carrier costs and validate live behavior. The guarded future/full-order path below submits once; processed,
   partial and collected shipments require review. No cancellation acknowledgment
   proves charge recovery or return of goods.
6. Finish signed provider-origin callback acceptance and physical courier testing.
   Polling remains available, but does not itself prove who received the goods.

The full paid courier-delivery journey is not launch-verified until its doorstep
handover and buyer-acceptance path is completed. Store pickup and its previously
accepted Payluk journey remain separate. Switching sandbox/live credentials uses
the same services. Apply migration `t02k20261202` before restarting API, worker
and dispatcher; it retains courier cancellation submission fences. No key or
test-only implementation is added.

## Webhook configuration correction

The owner now reports no webhook URL visible in the portal. Treat the current
setting as unset/unconfirmed, even though earlier simulator requests reached the
API. Check the correct account and Test versus Live configuration before saving:

```text
https://api-dev.martsplaza.com/api/v1/integrations/shipbubble/webhook
```

No dashboard setting was changed by this work. Historical reachability and missing
signature logs do not prove the current dashboard setting. Signature validation
remains enforced; the documented sandbox signing discrepancy still needs resolution.

## Parcel manifests and waybills

Each parcel exposes the name, package count and measured unit weight from its
saved paid-plan quote. This is the packing manifest, not proof of product quality.
Where the canonical booking includes `waybill_document`, an owned merchant API
route opens it with HTTP 303. The API returns only a relative authenticated route,
not the remote document URL in general order JSON. Current-account binding and
booking state are checked again. Buyer/other-store access is denied. Cancelled,
failed or returned bookings do not expose a usable waybill.

The target must be HTTPS on an exact configured document host, with no credentials,
unexpected port, fragment, control characters or backslash tricks. The endpoint
does not fetch the URL server-side or forward Payluk/Shipbubble keys. It uses
private/no-store and no-referrer responses; the UI opens a new tab with noopener
and noreferrer. The courier-provided PDF may contain recipient details; it is
available only through the owned merchant boundary. No PDF contents or URL tokens
are exported to telemetry.

```dotenv
# Compose; direct .env uses the name without MP_.
MP_SHIPPING_DOCUMENT_ALLOWED_HOSTS=["storage.googleapis.com"]
```

This configurable default matches the documented example storage host. Add other
confirmed courier document CDNs by configuration, not code. Unapproved/missing or
expired links require booking refresh/support; the app does not invent a document.

## Cancellation after labels exist

A cancellation request remains recorded, but its refund cannot execute until
all booked parcels have exact canonical cancellation evidence and none of their
retained verified history reports pickup/transit/delivery. Unknown outcomes,
wrong-account scope, missing evidence or an unusually large history stay under
review. The buyer sees that courier cancellation checks are pending.

A later `cancelled` snapshot does not erase a prior pickup. Collected goods need
return/after-sales reconciliation, not an undispatched-cancellation refund. This
hold does not change the buyer's approved entitlement or silently deduct carrier
costs; the previously agreed fault/fee policies remain.

For a final whole-order cancellation, the existing tracking worker can now submit
the published `POST /shipping/labels/cancel/:order_id` once per original label.
It requires a paid order, original owner/store/provider/paid-plan binding, exact
verified read history without collection, and a pickup date strictly after today
in `SHIPPING_TIMEZONE`. Same-day/processed/adverse or partial-order labels require
review. A seller-response wait must finish before cancellation can begin. Final
buyer cancellation or wait expiry commits a durable tracking wake in the same
transaction; regular polling also catches up after interrupted work.

Migration `t02k20261202` adds a per-label immutable submission fence before HTTP.
Timeouts, lost acknowledgments and worker crashes permit canonical lookups only;
they never repeat the cancel POST. A successful acknowledgment means waiting,
not final cancellation. HTTP 400 means review. The existing account-wide rate
budget and polling retries apply; no duplicate-submission retry or fee guess is
introduced. Operator tracking reports include scoped cancellation state/reason
counts without customer or shipment identifiers.

All current labels still need verified cancellation without earlier collection
before a pre-dispatch refund is eligible. This does not prove that Shipbubble
refunded its shipping charge. Actual scheduled whole-order cancellation and replay passed sandbox acceptance
(E-T02-017). Cost return, live behavior and handling processed/collected/partial
shipments remain pending.

## Focused provider clarification

The [prepared operations questions](shipbubble-delivery-operations-questions.md)
cover rider OTP/POD, collection instructions, cancellation/return and document
hosting. They have not been sent. These are the remaining exact contract gaps;
local passing tests do not replace physical/provider acceptance.


## Confirmed cancellation display

After all quantities are held and every retained original label has exact canonical
cancellation evidence without prior collection, the read-only courier card shows
**Courier booking canceled** and retains original parcel history. Original buyer,
store, owner and provider/paid-plan bindings remain required. Booking, collection
and waybill actions stay disabled. This corrects a review/hidden-history display
found during actual sandbox acceptance; it does not confirm a refund or handover.
See [the actual sandbox evidence](../implementation/evidence/shipbubble-sandbox-cancellation-2026-12-02.md).

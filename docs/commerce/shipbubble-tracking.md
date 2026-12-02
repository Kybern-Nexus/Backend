# Shipbubble signed notifications and canonical tracking

The normal shipping integration now accepts signed notifications, queues durable
canonical lookups and catches up through the dispatcher when notifications are
missed. Test and live use the same handler, schema, queue and worker flow.

## Configure and run

Apply migrations through `t02e20261119d` using the
[local migration guide](local-provider-migrations.md), then recreate the API,
worker and dispatcher from the same revision. The existing booking records are
preserved; the dispatcher seeds tracking for known current-account bookings.

With `SHIPPING_ENABLED=true`, these settings default to enabled:

```dotenv
MP_SHIPPING_TRACKING_ENABLED=true
MP_SHIPPING_WEBHOOK_ENABLED=true
MP_SHIPPING_TRACKING_INTERVAL_SECONDS=900
MP_SHIPPING_TRACKING_WINDOW_SECONDS=7776000
```

The examples above are Compose variables. Direct application settings omit `MP_`.
The interval is normal background polling, not a guarantee that a courier operates
or updates every fifteen minutes. The window is ninety days from booking for
periodic polling. Authenticated notifications and merchant manual refresh can
still request a lookup of a retained known booking outside that polling window.
Account pacing, provider quotas and worker capacity apply; delayed/stale states
are visible rather than represented as fresh tracking.

Configure Shipbubble's **Test Webhook URL** for sandbox credentials, or the live
webhook URL for production credentials, to:

```text
https://YOUR-PUBLIC-BACKEND/api/v1/integrations/shipbubble/webhook
```

It must reach the backend over public HTTPS. A local tunnel can be used during
owner testing. The callback accepts POST JSON and `x-ship-signature`; it does not
use browser cookies or CSRF. Its authority is raw-body HMAC-SHA512 with the
configured Shipbubble API key. No additional signing secret is assumed.

## Processing and recovery

1. Authenticate raw bytes before accepting any event or account reference. Reject
   malformed signatures, repeated JSON keys, non-finite numbers and oversized
   bodies. Unknown signed event types are retained as ignored, not financial work.
2. Commit the encrypted payload and a scoped fingerprint before acknowledging
   HTTP 200. No provider request occurs inside the callback. If durable intake
   fails, do not falsely acknowledge success: the provider must retry.
3. Match only a provider reference already stored by this account's booking
   submission. Unknown references remain unmatched; they never adopt a shipment. Catch-up can
   link a retained notification only after our booking submission independently
   records the same account-scoped reference.
4. Coalesce duplicate/replayed bodies and signals for a booking. Queue only
   internal references through the existing outbox and critical worker lane.
5. After the database consumer commits, the worker performs a scoped GET using
   the saved booking reference. Canonical identity, address and fee validation
   remains the same as manual refresh. Encrypted observations are retained.
6. Durable leases, stale-reader fencing, retry backoff and dispatcher catch-up
   survive a crash before or after consumer acknowledgement. Signals arriving
   during a read request another lookup. A timeout never resubmits a booking.
7. The dispatcher also creates/requeues due tracking work without webhooks.
   Ordinary polling is bounded by the configured window and batch size, sharing
   the existing account-wide API budget with merchant shipping operations.

Out-of-order notifications request a new canonical read; their supplied status
never overwrites the booking directly. The documented simulator also sends signed
root-level shipment snapshots without an `event` field. Valid known-shape snapshots
are normalized internally as `shipment.snapshot` and have the same limited role.

Tracking keeps operating when **new booking** submissions are disabled, provided
shipping/tracking remain enabled. Disabling the entire provider pauses external
work. Changing keys or provider scope cannot process old-account bookings as if
those records belonged to the new account/environment.

## What merchants see

The courier delivery page refreshes its API data periodically and displays
courier-reported status separately from booking verification and last automatic
lookup time. Unknown statuses do not become completion. Queued, delayed, stale
or review states remain explicit. Manual refresh remains available for known
bookings; no user is asked to enter raw shipment IDs.

**Carrier-reported delivery is not verified buyer receipt and never releases
Payluk funds.** This slice does not mutate commerce shipments, order items,
receipt timers, refunds or escrow. Order/item linkage and the verified-handover
bridge remain separate work. A fee mismatch remains review even if the carrier
reports delivery.

## Operator check

From Backend, with the application services running:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml exec -T api venv/bin/python -m api.modules.shipping.report
```

This is read-only and reports account-scoped aggregate cursor/delay/overdue and
unmatched-notification counts, plus server UTC and all-retained notification state
counts with duplicate/latest-received/latest-seen timestamps. There is no short
intake cutoff. No contact details, credentials or shipment references are exposed. Existing queue telemetry and the fixed `shipping.track` /
`shipping.refresh` spans expose work and response-time behavior. A webhook HTTP
200 proves durable receipt, not that a courier status has been verified.

## Provider-backed acceptance still required

Shipbubble documents a sandbox helper:
`POST /v1/shipping/labels/webhooks/:order_id` with `status_code` set to `pending`,
`confirmed`, `picked_up`, `in_transit`, `completed` or `cancelled`. It sends to the
configured Test Webhook URL. This is a test tool, not a special application flow.
Do not invoke it with live credentials or treat it as actual delivery evidence.

The public HTTPS receiver and application-created sandbox bookings already exist;
callback acceptance is not waiting for another tunnel or booking. On 25 November,
Shipbubble's simulator acknowledged sending but the receiver logged missing
`x-ship-signature` headers and returned HTTP 401. An independently signed control
through the same URL succeeded. Provider-origin signed callback acceptance remains
unresolved; authentication must stay enforced. These are recorded observations,
not a claim that the deployed receiver was rechecked today.

The creation-fee versus lookup-summary discrepancy is resolved by preserving the
original verified wallet receipt and treating the optional list summary separately.
Complete contradictory receipts still require review. See the
[issue 6 acceptance evidence](../implementation/evidence/shipping-issue-6-completion.md).
The automated checks use signed synthetic callbacks and a synthetic provider
transport against real PostgreSQL/API/worker contracts; they do not claim actual
carrier delivery or a provider-sent callback has occurred.
Provider callback examples have inconsistent event fields; the implementation
supports documented root-level events and the documented event-less snapshot,
not arbitrary envelopes. Confirm actual delivery shape, retry/consistency behavior
and account quotas during acceptance. Retention/archival of encrypted webhook
and booking evidence remains part of the platform privacy/operations release
work; this migration refuses to discard populated tracking evidence.


## Issue 6 acceptance update

See [completion evidence](../implementation/evidence/shipping-issue-6-completion.md).
Actual full and partially cancelled sandbox orders now book and recover through
the common services. The old fee-summary comparison has been corrected without
weakening full receipt validation. Shipbubble's simulator acknowledges sends,
but the development receiver has only the separately constructed signed probe;
provider-origin delivery is not yet accepted. No webhook status itself confirms
buyer receipt or releases proceeds; canonical polling remains the fallback.

## Resume verification — 2 December 2026

After the Payluk changes were pushed, the current booking, tracking, checkout-rate
and paid-order bridge suites passed **52 checks**. The original provider-callback
acceptance failure remains open and separate from those local results. See
[resume evidence](../implementation/evidence/shipbubble-resume-2026-12-02.md).

For the fresh simulator retry and precise EC2 diagnostics, see
[callback acceptance](shipbubble-webhook-acceptance.md). The operator report's
new fields require deploying the current code; the log check works on the existing
receiver. Simulator acknowledgment remains distinct from receiver delivery.

### Fresh receiver evidence — 2 December

The owner supplied EC2 logs confirming eight simulator POSTs across four retry
pairs from 06:35–06:50 UTC. Every request arrived without x-ship-signature and
returned HTTP 401. Callback routing is established; signed provider-origin
acceptance remains blocked on the signing discrepancy. See
[exact receiver evidence](../implementation/evidence/shipbubble-unsigned-callbacks-2026-12-02.md).
This supersedes the earlier pending-log wording, not the signature requirement.

### Canonical collection bridge

A current verified API lookup can now record that paid-order collection has
started. Raw callbacks still only wake canonical reads. Booking confirmation or
an unknown status never becomes collection, and collection never establishes
buyer handover, receipt or Payluk release. Source-specific timeline/notification
copy distinguishes courier-reported progress from seller acknowledgment. See
[courier handover flow](courier-handover-flow.md) for replay/reconciliation,
waybill access and the courier-cancellation refund hold.


## Scheduled cancellation writer (2 December 2026)

Apply migration `t02k20261202` before recreating API/worker/dispatcher. The existing
tracking handler also processes final whole-order cancellations of future scheduled
labels, with immutable per-label submit-once fences and canonical read-only recovery.
Acknowledgment never unlocks refunds; exact cancellation history does. Full rules
and unsupported cases are in [the courier flow](courier-handover-flow.md#cancellation-after-labels-exist).
`report` now includes current-account `cancellation_states` grouped by fixed reason.
No dashboard change or actual provider cancellation was performed by these local tests.


Actual scheduled whole-order cancellation and replay passed sandbox acceptance on
2 December 2026: two original labels read as cancelled, two cancellation attempts
total before/after replay, courier refund hold cleared, no handover/financial release.
The read-only canceled-state display retains original parcels. Waybill PDF, carrier
charge-return, rider proof and signed callbacks remain open. See
[the acceptance record](../implementation/evidence/shipbubble-sandbox-cancellation-2026-12-02.md).

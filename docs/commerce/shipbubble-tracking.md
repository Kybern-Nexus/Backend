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
unmatched-notification counts, without contact details, credentials or shipment
references. Existing queue telemetry and the fixed `shipping.track` /
`shipping.refresh` spans expose work and response-time behavior. A webhook HTTP
200 proves durable receipt, not that a courier status has been verified.

## Provider-backed acceptance still required

Shipbubble documents a sandbox helper:
`POST /v1/shipping/labels/webhooks/:order_id` with `status_code` set to `pending`,
`confirmed`, `picked_up`, `in_transit`, `completed` or `cancelled`. It sends to the
configured Test Webhook URL. This is a test tool, not a special application flow.
Do not invoke it with live credentials or treat it as actual delivery evidence.

Actual Shipbubble-to-application callback acceptance remains pending a configured
public HTTPS endpoint and an application-created sandbox booking. The automated
checks use signed synthetic callbacks and a synthetic provider transport against
real PostgreSQL/API/worker contracts. They do not claim actual carrier delivery
or a provider-sent callback has occurred.

The earlier sandbox booking's creation fee versus lookup fee discrepancy is
still unresolved; see [booking evidence and limits](shipbubble-booking.md).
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

# E-07 order and fulfilment notification slice — 7 November 2026

Revision: Backend `3d9f075` plus cumulative E-07 working tree; Frontend
`fd5a940` plus notification-link validation. E-07 remains in progress.

## Implemented sources

| Source event | Canonical evidence | Recipients |
| --- | --- | --- |
| `notifications.order_paid` | Confirmed payment, sealed allocation, exact stock scope and frozen fulfilment event | Buyer and accessible current merchant |
| `notifications.order_dispatched` | Immutable merchant-reported dispatch event | Buyer |
| `notifications.order_pickup_ready` | Immutable pickup-ready lifecycle event with current packed scope | Buyer |
| `notifications.order_handover_verified` | Exact current verified handover proof | Buyer and accessible current merchant |
| `notifications.order_receipt_confirmed` | Buyer-owned exact-quantity receipt confirmation linked to that handover | Accessible current merchant |

Each source is enqueued in its domain transaction with a deterministic ID derived
from its immutable record and event kind. Exact command retries and source
redelivery do not create another notification. Source payloads contain only
order and domain-record references. They contain no amounts, addresses, carrier
references, handover codes or item/customer/chat details.

The shared source context now supports recipient-specific in-app destinations.
Buyers open `/orders/{order}` and merchants open `/seller/orders/{order}`. IDs are
internal URL values, never visible labels. The inbox allowlist accepts precisely
these known order paths and the existing conversation path; arbitrary origins,
APIs, query redirects, fragments and malformed identities are rejected. Existing
approved card/link layout and labels are preserved. Screen authorization remains
the server's responsibility; a link is not an access grant.

## Freshness and authority boundaries

Creation and external-send reservation re-read current payment/allocation,
order/scope, fulfilment and recipient access. Wrong source/order linkage,
future-dated evidence, payment recovery, canceled fulfilment and obsolete states
suppress work. Paid-order alerts stop once preparation advances. Dispatch prompts
stop after verified handover. Pickup-ready prompts stop after explicit buyer
notice acknowledgment, changed packed scope or pending scope/refund decisions.
Inactive recipients do not receive messages. A suspended/deleted storefront does
not remove its buyer's historical paid-order access; inaccessible merchant
workspaces do not receive merchant links.

Packing alone does not claim pickup readiness. Dispatch copy explicitly says
merchant-reported and does not claim verified delivery. Pickup notification
creation or provider acceptance cannot create the buyer's `notice` record or
start the seven-day collection window. The existing explicit buyer acknowledgment
still controls that window. Handover and item receipt copy do not claim quality
acceptance, completed release or payout. Notification work never confirms a
receipt, changes stock, moves a ledger balance or modifies a business deadline.

The existing durable channel pipeline retains preferences, current sessions,
limited retries, persisted recovery and no automatic resend of uncertain effects.
Historical inbox entries remain history; their links reopen current canonical
state. No historical order backfill or new operational deadline is introduced.
Deploy source-aware workers before new API producers. There is no schema or
provider dependency change.

## Validation

- Initial order/fulfilment/receipt integration selection: **74 passed in 38.56s**.
- Extended order notification, fulfilment, receipt, delivery/reminder and seller
  review regression selection: **112 passed in 56.65s**. These selections overlap;
  they are not additive unique-test counts.
- Real RabbitMQ/Celery notification selection: **4 passed in 19.02s**, including
  buyer/merchant paid-order routing and redelivery, seller review routing and
  existing actual SMTP delivery to loopback Mailpit.
- Real-API inbox/preferences/conflict/conversation navigation browser regression:
  **1 passed in 33.3s**. This regression exercises the existing conversation link;
  new merchant-order destination routing is covered by API/broker and strict link
  policy checks, not a separate merchant-order browser journey.
- New notification-link policy file passed using Node's test runner. Frontend
  TypeScript, focused ESLint and production Next.js webpack build passed.
- Focused Ruff syntax/import-use checks, formatting and whitespace checks passed
  for the new source and affected verification files.

The checks cover real isolated PostgreSQL facts, transaction rollback, exact
command replay, source/channel deduplication, buyer/merchant destinations,
obsolete queued-send suppression, scope mismatch, inactive recipient and
suspended merchant behaviour, privacy canaries and unchanged ledger balances.
Real worker tests use the dedicated test broker vhost and unique queues. No
external financial, delivery, model or push provider is contacted.

Reproduction uses the existing isolated configuration:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_order_notifications.py verification/test_order_fulfilment.py verification/test_fulfilment_lifecycle.py verification/test_receipt_confirmation.py verification/test_notification_delivery.py verification/test_notification_reminders.py verification/test_seller_review_notifications.py -q --tb=short
```

Broker runs require the dedicated `martsplaza_verify` vhost, unique
`verify.tasks.*` / `verify.dead.*` queues and broker-test opt-in, as described in
the foundation evidence. Run database/browser fixtures sequentially.

## Remaining E-07 work

Order extensions/cancellations, offer/reservation expiry, return/dispute/support
activity and authoritative refund/release/withdrawal outcomes remain explicit
implementation work. Complete workflow observability coverage, dashboards,
actual alert routing, export-outage drills and owning runbooks. Existing
production/provider activation and operations signoffs remain open. This slice
is not completion of E-07 or live-provider/browser-device acceptance.

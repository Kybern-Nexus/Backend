# E-07 workflow notifications and operational integration

E-07 application integration is complete; production acceptance remains gated by
real provider/device delivery and operational/security signoff. The earlier slice
notes below are historical; the completion integration supersedes their planned
items. See the completion evidence for final validation and deployment limits.

## Coverage map

| Workflow | State | Contract / remaining work |
| --- | --- | --- |
| Issued offers and accepted deal summaries | Implemented in E-05 | Canonical offer validity, scoped participants and no implicit payment/stock authority |
| Verified receipt review reminders | Implemented in E-05 | Original 24/48-hour reminders revalidate due window and unconfirmed/unheld quantities |
| Buyer-consented seller review | Implemented in this slice | Requested, approved, declined, buyer-withdrawn and seller-revoked updates |
| Offer/reservation expiry and approved deadline families | Implemented | Original offer deadline and actual reservation expiry facts; no invented business reminder schedule |
| Paid orders, dispatch, pickup readiness, verified handover and exact buyer receipts | Implemented in order-update slice | Recipient-specific order links; notifications do not acknowledge collection, receipt or money movement |
| Fulfilment extensions/cancellations and existing deadlines | Implemented | Canonical immutable activity; preserve original promises and explicit consent |
| Returns, disputes and assigned support activity | Implemented | Current ownership/grants/assignment; no evidence or private discussion in payloads |
| Refund, release and merchant withdrawal updates | Implemented; live providers gated | Canonical terminal outcomes/booked release facts, never intent or provider request acceptance |
| Workflow traces/metrics/audit coverage | Implemented | Canonical append-only facts/outbox receipts, propagated traces and bounded read-only diagnostics |
| Dashboard, alerts, export-outage drills and runbooks | Local integration implemented | Real local rule/receiver path; production paging and signoff remain external gates |

## Seller-review source contract

`api.modules.notifications.seller_reviews` maps canonical review states to five
reference-only source events:

- `notifications.seller_review_requested`: notify the current merchant after the
  buyer explicitly agrees to wait.
- `notifications.seller_review_approved` / `_declined`: notify that buyer that the
  seller updated the review. Approval does not accept a deal or secure stock.
- `notifications.seller_review_withdrawn`: notify the merchant when the buyer
  explicitly withdraws the request.
- `notifications.seller_review_revoked`: notify the buyer when the seller revokes
  the scoped approval.

The domain command and source event share one caller-owned transaction. A UUIDv5
of review identity and event kind makes repeated publication deterministic; the
outbox/inbox and per-channel delivery identities supply redelivery protection.
Payloads contain review/negotiation references only. They contain no price,
private minimum, conditions, conversation text, customer profile or destination.
Notification text is fixed, and the in-app link opens the existing authorized
store conversation. Existing E-05 preferences, active sessions, Web Push settings
and SMTP configuration still govern each channel.

Before creating notifications and before reserving an external send, the worker
re-reads the canonical review, negotiation, store and participants. It suppresses
closed negotiations, suspended/deleted stores, inactive/deleted participants,
wrong buyer/scope, changed review state, expired approvals and decisions no
longer attributable to the current store owner. A queued request therefore does
not alert the merchant after a decision/withdrawal; a queued approval does not
survive revocation/expiry. Already-created inbox history is retained with a link
to the current authoritative conversation; notifications are not authorization.
Automatic negotiation close/agreement cleanup can withdraw pending domain
reviews; those obsolete request alerts are suppressed rather than reinterpreted
as explicit buyer-withdrawal notifications.

Only new committed transitions emit these added source events. Existing historical reviews are not automatically backfilled; any recovery tool must preview bounded, currently eligible records rather than broadcast old decisions.

No new timeout, schema migration, provider SDK or browser UI is introduced.
Deploy compatible workers before enabling the API producer. Older workers do not
know the added source types. The worker derives all source routes from the shared
source-event registry, avoiding an unregistered event family.

## Observability and recovery

The existing conversation mutation span supplies the persisted source trace
parent. Work consumption and subsequent channel work preserve that trace.
Metrics use the existing finite operation/outcome vocabulary; prices, conditions,
participant names, IDs and free text do not become metric labels. Source refs
remain the internal audit/correlation seam; logs and telemetry are not financial
or business authority.

Use [notification operations](notification-operations.md) for content-free
inspection, definitive-failure retry and suppression of uncertain effects. Do not
blindly resend an uncertain external effect. Source records and immutable delivery
history distinguish historical action from current send eligibility. Existing
export-outage handling is covered by the completion drill below; the initial
seller-review slice did not itself add dashboards or claim production paging.

## Validation — 7 November 2026

- Seller-review lifecycle, existing conversation/delivery and telemetry selection:
  **61 passed, 1 skipped in 10.07s**. The skipped existing broker-dependent check
  is not counted as covered by this run.
- Real RabbitMQ/Celery notification selection: **3 passed in 16.07s**, including the
  new seller-review source route and duplicate delivery, plus existing source
  routing and actual SMTP delivery to local Mailpit.
- Focused Ruff syntax/import-use checks and formatting passed for the new module
  and affected verification files. No frontend code changed, so no frontend
  build/browser acceptance is inferred or required for this backend-only slice.

The new cases cover transaction rollback, canonical owner/buyer recipients,
deterministic publication/consumption, obsolete queued-send suppression, approval
expiry/revocation, withdrawn requests, inactive participants, closed/suspended/
deleted state, mismatched scope/buyer, and persisted trace propagation without a
private-text canary. Tests use real isolated PostgreSQL and local workers;
external model/financial/push services are not contacted. Local SMTP is Mailpit.

Reproduce ordinary checks using the established isolated verification setup:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest verification/test_seller_review_notifications.py verification/test_conversations.py verification/test_notification_delivery.py verification/test_telemetry.py -q --tb=short
```

Broker checks additionally require `MARTSPLAZA_BROKER_TESTS=1`, the dedicated
`martsplaza_verify` broker vhost and unique `verify.tasks.*` / `verify.dead.*`
queues, as documented in the E-05 foundation evidence. Run them sequentially with
other database/browser fixtures. No live provider or production queue is a test
target.

## Release acceptance still required

The completion integration below supplies the remaining workflow families,
dashboards, local alert routing, export failure drills and owning runbooks.
DEC-07 operational/security signoff, DEC-10 real-device/sender acceptance, DEC-11
production web acceptance and financial/delivery partner gates remain explicit.
Local implementation does not mark production readiness verified.


## Order and fulfilment integration

The [order-update evidence](evidence/e-07-order-updates-2026-11-07.md) records the
five canonical order sources, buyer/merchant destinations, stale-state
suppression and the associated database/broker/frontend checks. This supersedes
the earlier planned status of these core order updates; the completion bridge
below covers extensions, cancellations and the other activity families.

## Completion integration — canonical activity bridge

The remaining append-only workflows now share `notifications.activity`: paid
cancellation requests/decisions; fulfilment extension proposals/decisions and
cancellation requests; case opening/statements/escalations; return proposals,
acceptance, verified receipt and problem/window events; mutual resolutions and
human review activity; authoritative refund receipts, booked item-release
receipts and withdrawal outcomes; and active support assignments.

The bridge uses allowlisted SQLAlchemy mapper `after_insert` listeners, registered
once for API/workers. It inserts reference-only outbox rows through the same
transaction connection, without a second session, asynchronous side effect or
Session mutation during flush. Caller and savepoint rollback remove both records.
Deterministic per-record/event IDs prevent republishing the same fact. Raw SQL
imports are intentionally not event producers and require a reviewed recovery
procedure. Unrelated model changes are not captured.

Domain records stay authoritative. Send context revalidates record/scope links,
current participant ownership, merchant availability, current financial outcome
and support grant/assignment/conflict rules. Uncertain/pending provider effects
cannot become a completed refund/withdrawal notification; financial copy always
points to exact current status/holds and never instructs money movement. Staff
alerts contain no case identity/content, require active current grants and point
to the MFA-protected support queue. No staff authority is conferred by a message.
Case/return discussion and evidence remain encrypted in their domain records;
notification bodies contain fixed generic text only.

Offer expiry uses a persisted deadline at the offer's original expiry, with a
canonical due/acceptance/supersession check. Reservation expiry is emitted only
from an actual expired-reservation fact, after stock accounting, not merely from
elapsed wall-clock time. Existing receipt, dispute escalation, return and
cancellation timers retain their original clocks. No new seller-review timeout
or repetitive reminder schedule is invented: pending review already has its
consented-request notification; additional business reminder policies require
product scope beyond these existing deadlines.

Notification monitoring, dashboard, rule tests, real local alert delivery and
export-outage acceptance are described in the [operations runbook](notification-operations.md#monitoring-and-alerts)
and completion evidence. Production sender/device acceptance, real paging
receivers/escalation ownership and provider/security signoffs remain release
gates. Local pipeline success does not establish those external outcomes.

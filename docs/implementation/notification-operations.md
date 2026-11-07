# Notification delivery operations

These are trusted server-operator commands, not buyer/merchant/support browser endpoints. They require controlled access to the Backend runtime and its database credentials. `--operator` is an accountable reference for the audit trail; it is not authentication or authorization by itself. Do not expose this module through an HTTP route or grant server access merely to resend mail.

## Inspect without exposing content

Run inside the configured Backend runtime:

```sh
python -m api.modules.notifications.operations summary
python -m api.modules.notifications.operations list --channel email --state failed --limit 25
python -m api.modules.notifications.operations list --channel push --state uncertain --limit 25
```

The summary reports per-channel state counts, oldest queued time and expired running leases. Lists are capped at 100 and return only the technical delivery reference, channel, state, attempt count and exact update timestamp. They exclude addresses, user IDs, endpoints, subscription keys, message text and private business terms. Delivery references are operator identifiers, not buyer-facing labels.

- `queued`: waiting for an eligible attempt or safe retry.
- `running`: a committed send reservation exists; do not manually replay it.
- `accepted`: SMTP/push service accepted it; this does not prove receipt, reading or device display.
- `failed`: a definitive rejection/configuration failure or bounded retry exhaustion; inspect and fix the cause before a controlled retry.
- `uncertain`: transport loss or expired in-flight reservation means an effect may already have occurred. Never blindly resend it.
- `suppressed`: a policy, current domain state, session/subscription change or explicit operator decision prevents further delivery.

If running leases are expired, investigate the worker, dispatcher, persisted deadline and outbox health first. Do not bypass leases, edit states directly, disable locks or change business deadlines. Use existing audited outbox procedures for dead work when appropriate; do not manufacture a second source event.

## Retry a definitive failure

First fix the cause and review current account/domain/provider conditions. From `list`, obtain the delivery reference and its exact `updated_at`. Generate a fresh command UUID (for example `uuidgen`). Preview the action:

```sh
python -m api.modules.notifications.operations recover \
  --channel email --delivery-id DELIVERY_UUID \
  --action retry_failed \
  --expected-updated-at EXACT_ISO_TIMESTAMP \
  --operator ops/ACCOUNTABLE_OPERATOR \
  --reason configuration_fixed \
  --command-id COMMAND_UUID
```

Replace placeholders with inspected values. The command defaults to dry-run and writes no delivery/job/audit changes. Add `--apply` only after reviewing the preview. Other supported retry reasons are `provider_recovered` and `failure_reviewed`. The exact timestamp prevents stale recovery; a changed delivery must be inspected again.

An applied retry atomically writes an immutable audit receipt and queues one new bounded delivery budget. The previous attempt count/state/timestamp remain in that receipt. The worker rechecks current recipient eligibility, preferences, domain state, push session/subscription and configuration before any send. A retry command does not override those checks or promise delivery. Reuse the same command UUID and identical inputs after a lost CLI response: it replays the audit decision without creating another send. A reused command with different inputs is rejected.

## Resolve an uncertain send without resending

Use the stable SMTP Message-ID/provider records where available to investigate. Do not infer delivery from the absence of an error. This foundation deliberately does not let an operator convert uncertainty into a new send or fabricate accepted/delivered status.

After review, the supported no-resend action is:

```sh
python -m api.modules.notifications.operations recover \
  --channel email --delivery-id DELIVERY_UUID \
  --action suppress_uncertain \
  --expected-updated-at EXACT_ISO_TIMESTAMP \
  --operator ops/ACCOUNTABLE_OPERATOR \
  --reason reviewed_no_resend \
  --command-id COMMAND_UUID
```

Preview first; add `--apply` for the recorded decision. This suppresses further activity and does not claim the earlier message was accepted, received or read. Push uses the same interface with `--channel push`. Accepted, suppressed, queued and running records cannot be retried through this command.

## Audit and migration

Migration `e05e20261107e` creates immutable recovery receipts. Update/delete attempts are rejected by a database trigger. Receipts retain command identity, channel/delivery reference, operator, reason, prior state/attempt count/update timestamp and action result. No message/recipient/endpoint data is copied into the audit. The downgrade refuses to discard populated audit data; plan retention/export rather than disabling its guard.

Manual recovery changes only notification work. It never confirms receipt, extends an offer/reservation/return window, settles a dispute or moves funds. Browser dashboards and actual alert/runbook rollout for every workflow remain E-07/release work; these commands provide the E-05 operational foundation.

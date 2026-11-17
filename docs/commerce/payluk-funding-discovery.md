# Recovering missing funding webhooks

The staging dispatcher now discovers existing owned Payluk bindings without a
capture checkpoint. It schedules the normal two-read canonical workflow without
requiring a funding webhook. The discoverer makes no provider requests itself.
Every read still uses the shared account budget, lease, timeout and cooldown.

Discovery is bounded and checks environment, merchant, credential scope and
commercial provider. Owner/order/attempt locks serialize concurrent starts. It
never creates a provider resource, adopts an external order/customer, reopens a
review checkpoint or marks money paid. Invalid bindings receive a review
checkpoint so they do not starve subsequent candidates. Expired/canceled orders
use the existing historical funding and recovery rules if money is found.

A valid unpaid response resets the consecutive provider-failure retry count and
schedules the next read slowly. Defaults:

- `PAYLUK_CAPTURE_PENDING_INTERVAL_SECONDS=300`: five minutes between valid
  unpaid checks, also respecting the account-wide minimum interval.
- `PAYLUK_CAPTURE_PENDING_WINDOW_SECONDS=86400`: at most 24 hours from checkpoint
  creation. Still-unpaid evidence then enters `pending_window_elapsed` review.

Compose uses matching `MP_` variables in `.env.compose`. These are independent of
the provider-error retry limit. Errors still exhaust the bounded failure budget;
known review/dead deliveries require explicit maintenance handling. Valid pending
reads retain encrypted evidence and consume provider/storage capacity; this is
not an unlimited free polling service. Configure frequency/window for the
partner's confirmed account limits before launch.

Capture and reconciliation gates must both be enabled. Application remains a
separate default-off gate. The original creation proof, exact amount/customer/
reference/escrow binding and both independent canonical reads remain required.
No webhook payload or browser success redirect becomes capture authority.

This closes initial funding discovery only. Once a checkpoint is verified or in
review, it is not automatically rotated. Periodic settlement-change detection
for already-verified payments is still pending; existing signed adverse webhooks
continue to create assigned settlement review cases.

# Actual Shipbubble signed sandbox intake — 6 December 2026

Verified boundary: provider-origin sandbox callbacks reached the deployed API,
passed the enforced signing contract and were durably accepted. This supersedes
the missing-signature blocker observed on 2 December for this tested sandbox run.

Owner confirmed the Test Webhook URL is saved as
https://api-dev.martsplaza.com/api/v1/integrations/shipbubble/webhook.

Evidence, correlated with owner-provided EC2 application logs:

| UTC / WAT | Source | Result |
| --- | --- | --- |
| 08:32:11 / 09:32:11 | Independently sent unsigned control | 401, shipping.webhook.signature_missing |
| 08:32:12 / 09:32:12 | Independently signed control using retained sandbox key | 200 |
| 08:36:17 / 09:36:17 | Shipbubble sandbox simulator, first retained label | 200 |
| 08:36:19 / 09:36:19 | Shipbubble sandbox simulator, second retained label | 200 |

No signing bypass was added. The current webhook handler authenticates raw-body
HMAC-SHA512 with the configured API key, then commits intake before returning 200.
Both simulator sends were acknowledged in the private retained sandbox manifest.
The helper's final local report initially failed on an old isolated acceptance
schema after the acknowledgements were saved. We inspected that retained state,
upgraded only backend_shipbubble_acceptance to current migrations, and regenerated
the report without resending simulator operations or creating/funding labels.

The owner's deployed report at 08:43:51 UTC shows sandbox mode, tracking enabled,
3 active cursors, no reading/delayed/overdue cursor, 2 earlier matched messages
(latest 08:04:06 UTC), and 6 unmatched messages (latest 08:36:19 UTC). The fresh
simulator labels belong to the isolated acceptance DB, not deployed checkout
orders, so unmatched intake is expected. The two earlier matched messages are
separate historical deployed evidence, not proof our fresh probes matched.

Current docs rechecked: [webhook contract](https://docs.shipbubble.com/api-reference/webhooks)
and [sandbox simulator](https://docs.shipbubble.com/api-reference/webhooks/webhook-simulator-sandbox).
The documented rider_info object is nested inside courier; contact projection now
supports that shape as well as the previous top-level shape, with regression proof.

Remaining acceptance: correlate a known deployed paid shipment's own provider
callback to canonical read, carrier-delivery event and buyer notification/receipt;
physical pickup/waybill/delivery and live behavior; provider response on rider
OTP/POD and collected/partial shipment return/cancellation costs. Canonical polling
continues as recovery. No live financial operation was performed.

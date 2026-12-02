# Shipbubble simulator callbacks: confirmed unsigned at receiver

Recorded 2 December 2026 from EC2 API logs supplied by the owner in this thread.
These are logs of the existing deployed receiver, not a new deployment. Local
working-tree changes remain the operator-report/diagnostic slice on Backend
`e7dae0f`; Frontend `e861d26` is unchanged. No support message was sent.

## Actual observed requests

All eight POSTs reached `/api/v1/integrations/shipbubble/webhook`. Each has a
correlated fixed `shipping.webhook.signature_missing` event and HTTP 401.
Request identifiers, payloads, headers and credentials are intentionally omitted.

| UTC time, 2 December | Diagnostic | HTTP status |
| --- | --- | --- |
| 06:35:49.433324 | signature_missing | 401 |
| 06:35:51.727351 | signature_missing | 401 |
| 06:40:50.082368 | signature_missing | 401 |
| 06:40:51.990362 | signature_missing | 401 |
| 06:45:50.823532 | signature_missing | 401 |
| 06:45:52.766148 | signature_missing | 401 |
| 06:50:51.605398 | signature_missing | 401 |
| 06:50:53.319013 | signature_missing | 401 |

These correspond to the fresh two-label simulator sends and observed repeated
pairs roughly five minutes apart. The supplied excerpt shows four pairs, not
proof that the entire retry schedule has finished. The local time range is
07:35–07:50 WAT. This confirms incoming requests; it does not confirm successful
signature validation, persisted authenticated intake or canonical application.

## Interpretation and disposition

The application sees no x-ship-signature, so it rejects the requests before HMAC
verification or intake persistence. This is not evidence of a wrong API key or
JSON canonicalization error. The provider's successful-send response alone did
not establish delivery acceptance. The older independently signed control through
the same route remains separate historical evidence. No fresh signed control or
provider financial/shipping operation was needed to interpret these logs.

The official documentation still specifies HMAC-SHA512 using the API key and the
x-ship-signature header. Keep authentication enforced. Ask Shipbubble to check its
simulator sender/signing path and confirm sandbox versus live behavior; do not
assume live callbacks are unsigned from this sandbox observation. A valid signed
provider-origin callback, known-booking match and canonical worker refresh remain
the completion criteria. Polling remains the implemented fallback.

The [support clarification](../../commerce/shipbubble-webhook-acceptance.md) now
includes the fresh receiver evidence and timestamps. No more tunnel setup or
repeated unchanged simulator requests are required to establish this problem.
Local report/bookings/tracking checks remain the 56 passing checks in E-T02-012;
no runtime code changed in response to these logs, so they were not rerun.

**Outcome:** provider-origin callback acceptance is failed for this observed
sandbox delivery; receiver rejection is correct. Do not mark T-02 launch-verified
or replace this result with local/synthetic callback success. Live routes,
physical delivery and carrier cancellation/return acceptance remain the existing
separate DEC-03 work.

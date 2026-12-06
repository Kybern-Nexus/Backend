# Shipbubble callback acceptance

## Current result — 6 December 2026

Provider-origin sandbox callbacks now passed authenticated deployed intake (two
HTTP 200s at 08:36 UTC), with unsigned rejection intact. Owner confirmed the saved
Test Webhook URL. See [current evidence](../implementation/evidence/shipbubble-signed-intake-2026-12-06.md).
The missing-signature observations below are historical. Known deployed order →
canonical refresh → delivery notification/receipt and physical/live acceptance
remain separate; unmatched fresh labels belong to the isolated acceptance DB.


Updated 2 December 2026. Booking, canonical recovery and periodic tracking are
implemented. Provider-origin signed callback acceptance remains separate.

## Latest observation

The development API `/docs` returned HTTP 200. The retained isolated sandbox
scenario still has its two verified labels; no new shipment or wallet funding was
created. A fresh simulator retry for both labels completed at **06:35:51 UTC
(07:35:51 WAT), 2 December**, with two “Webhook sent successfully” acknowledgments.
Owner-provided EC2 logs now confirm that both requests reached the API and
arrived without `x-ship-signature`. The API returned HTTP 401. Three subsequent
retry pairs, roughly five minutes apart, had the same result. The local isolated
acceptance database is not the EC2 receiver and is not used as remote evidence.

The current official [webhook documentation](https://docs.shipbubble.com/api-reference/webhooks)
still specifies `x-ship-signature`, HMAC-SHA512 and the API key. The current
[simulator documentation](https://docs.shipbubble.com/api-reference/webhooks/webhook-simulator-sandbox)
does not establish a sandbox exception to signature checking. Do not disable or
bypass authentication to obtain an apparent successful callback.

The latest confirmed receiver observation is **2 December, 06:35–06:50 UTC**:
eight requests, all `shipping.webhook.signature_missing` and HTTP 401. This
confirms routing to the application and missing headers there, not a wrong-key
or HMAC mismatch. An independently signed control succeeded through the same URL
on 25 November; that remains historical control evidence, not a provider-origin
callback. Shipbubble must investigate the missing signing header on its simulator
path; signature validation remains enforced.

## Inspect the deployed receiver

On EC2 in `/opt/martsplaza-integration`, the existing API logs show request receipt
and fixed diagnostic codes without needing the new operator-report code:

```sh
docker compose --env-file .env.integration -f compose.integration.yaml logs --since 1h --no-log-prefix api 2>&1 | grep -F -e 'shipping.webhook.' -e '/api/v1/integrations/shipbubble/webhook'
```

Use a window that includes the actual retry time; an empty expired window is not
proof that delivery failed. Share only timestamps, fixed events and HTTP statuses.
A missing-signature rejection, a malformed/mismatched signature and a successfully
persisted intake are different results. A valid callback for an unknown booking
remains unmatched; it must never adopt an unrelated shipment.

## Aggregate report after deploying the update

Once the API image contains the updated report, run:

```sh
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api venv/bin/python -m api.modules.shipping.report
```

The existing summary fields are preserved. `server_utc` and `notification_states`
now add all-retained, current-account intake counts grouped by state, duplicate
deliveries, latest original receipt and latest seen time. There is no 30-minute
intake filter. The original timestamp stays old when the same body is delivered
again; `latest_seen_at` and `duplicate_deliveries` make that retry visible.
Counts describe retained authenticated messages, not raw HTTP requests. Rejected
unsigned requests never become accepted intake rows; check the existing logs.
No customer data, signature, credential or shipment reference is reported.

## Prepared support clarification (not sent)

Hello Shipbubble team,

We are integrating sandbox tracking callbacks at
`https://api-dev.martsplaza.com/api/v1/integrations/shipbubble/webhook`.
Your webhook documentation specifies x-ship-signature containing raw-body
HMAC-SHA512 signed with the API key. On 25 November our receiver logged simulator
requests without that header and returned HTTP 401. An independently signed
control through the same route succeeded. A fresh simulator retry on 2 December
produced two successful-send acknowledgments. Our EC2 application logs confirm
eight incoming requests across four pairs at approximately 06:35, 06:40, 06:45
and 06:50 UTC. Every request arrived without x-ship-signature and returned HTTP
401 with the fixed diagnostic shipping.webhook.signature_missing. The callback
URL routes to the application; this is not a JSON-body HMAC mismatch.

Please confirm whether the sandbox simulator includes x-ship-signature, whether
it uses the sandbox API key, and whether it differs from production callbacks.
If the simulator is unsigned, how can we exercise a provider-origin signed
sandbox callback? We will retain signature validation. Please provide a signed
test delivery or the exact documented sandbox signing contract. We can supply
private sandbox shipment references through your support channel if needed.

Thank you.

## Completion boundary

Accepted callback delivery requires a provider-origin event arriving at the
receiver, passing authentication, being durably stored, matching our known booking
and causing the canonical worker refresh. An acknowledged simulator call, an
independently signed probe or a status in the callback alone cannot replace that
chain. Periodic canonical polling continues as the implemented recovery path.

## Current portal setting

On 6 December the owner confirmed the Test Webhook URL is saved, and the two provider-origin sends were accepted by the deployed receiver. No dashboard mutation was performed by the agent. Verify Live configuration separately before live acceptance.

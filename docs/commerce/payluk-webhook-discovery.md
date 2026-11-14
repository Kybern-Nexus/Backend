# Temporary Payluk test webhook setup

This mode identifies the merchant scope from a **signature-authenticated** test
notification. It never adopts that scope automatically, dispatches reconciliation
jobs, marks an order paid, or moves money. It uses the existing encrypted intake
table, with every event held in `review`. No new migration is needed beyond c02e.
Production rejects this mode. It cannot run alongside operational Payluk flags.

## Local setup

After pulling Backend development, merge this into your private `.env.compose`:

```dotenv
MP_PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED=true
MP_PAYLUK_STAGING_WEBHOOK_ENABLED=false
MP_PAYLUK_STAGING_RECONCILIATION_ENABLED=false
MP_PAYLUK_STAGING_ONBOARDING_ENABLED=false
MP_PAYLUK_MERCHANT_ID=0
```

Keep the test keys, dedicated encryption keyring and active key from the private
environment download. Do not generate a replacement encryption key after storing
notifications. For direct Python execution, use the same settings without `MP_`.

Rebuild the local API using your existing ports and Compose overrides:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml up -d --build api
```

The migrate dependency runs first. Keep your tunnel process running and register
this path under Payluk **Test** settings (never the Live tab):

```text
https://<your-current-tunnel-host>/api/v1/integrations/payluk/staging/webhook
```

An unsigned request must return **401**, not 202:

```sh
curl -i -X POST http://localhost:8000/api/v1/integrations/payluk/staging/webhook \
  -H 'Content-Type: application/json' --data '{}'
```

Replace port 8000 with your existing API port. A 404 means disabled or an old API
image; 503 means intake/configuration/storage needs attention. Never bypass
signature verification to make a dashboard probe return success.

## Real provider test

If Payluk provides a signed test-event or redelivery control, use it for the Test
callback. Otherwise coordinate a **new synthetic staging escrow event** after the
receiver is ready. Existing completed payment tests will not automatically replay
when you save a callback URL. Do not pay the already-funded test escrow again.
Do not use live keys, real bank transfers, or actual customer information.

Check Payluk's webhook logs for delivery status. Successful durable intake returns
**202**; duplicates are recorded without extra jobs. Review the local summary:

The runtime image omits local operator scripts. Send this script through Python
stdin from your local Backend directory:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml exec -T api \
  venv/bin/python < scripts/report_payluk_webhook_discovery.py
```

The stdin command must run from the container's application working directory.
The summary prints candidate merchant scope/event/count only, with no customer,
bank, raw webhook or credential values. A valid signature proves possession of
the test secret; it is not sufficient evidence to change stock or financial state.
Confirm the candidate scope against Payluk before configuring operational intake.

Disable discovery after the test. Discovery records remain review-only; enabling
normal reconciliation does not promote them. Rotate/delete the temporary public
URL when done. No real public delivery is claimed until logs show actual intake.

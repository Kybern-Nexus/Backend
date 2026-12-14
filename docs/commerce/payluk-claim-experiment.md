# Payluk seller-claim sandbox experiment

Updated 14 December 2026. This diagnostic measures the provider contract without changing application release authority. The owner requested actual sandbox testing after Payluk support described `escrow.claimed` as a claim-request activation event. Public documentation instead describes closure as CLAIMED after the payment-time delivery window plus one day.

## Eligible claim follow-up — 11 December

**The eligible claim has now been executed once. Do not repeat it.** It returned
HTTP 200 at 13:42:31 WAT with OPENED/CLAIMED. Two independent reads kept that
state, completedAt stayed null, the seller had ₦0 available and ₦980 held, and
no matching released credit appeared. See
[the measured result](../implementation/evidence/payluk-claim-eligible-2026-12-11.md).
The [14 December follow-up](../implementation/evidence/payluk-claim-release-2026-12-14.md)
verified CLOSED/COMPLETED and exactly one matching ₦980 seller credit. Payluk
completed the escrow on 12 December at 14:00 WAT, about 24 hours and 17 minutes
after claim acknowledgement. Buyer notice timing and deployed callback receipt
remain unverified.

## Actual observations

| Experiment | Provider response | Independent follow-up |
| --- | --- | --- |
| New synthetic buyer/seller, ₦1,000 standard escrow, seller-paid fee, one-minute delivery window | Customer, permissions, top-up, escrow and funding operations acknowledged | Escrow `OPENED / ONGOING` |
| Early seller claim on the above escrow | HTTP 400, `Escrow cannot be claimed yet` | Escrow still `OPENED / ONGOING`; no matching seller credit in the subsequent scoped history read |
| Separate synthetic dispute control | Buyer dispute acknowledged with HTTP 200 | Escrow `OPENED / DISPUTED`; no matching seller credit in the subsequent scoped history read |

The claim fixture was paid at **10 December 2026, 11:23:42 WAT**. Documented claim eligibility is **11 December 2026, 11:24:42 WAT** (paidAt plus one minute plus one day). This is a calculated diagnostic eligibility time, not a provider-confirmed notification deadline.

The early response supports the documented restriction. It does **not** establish whether an eligible successful claim pays the seller immediately or starts another response window. That later operation was performed on 11 December; see the follow-up above. No accelerated provider clock or backdating was used. A read-only lookup of the earlier exact synthetic customer profiles found no reusable controlled fixture; no existing store/customer escrow was adopted.

Reports: `docs/implementation/evidence/payluk-claim-experiment-2026-12-10.json`. These contain timestamps, statuses and a one-way escrow correlation digest, without keys, emails, customer IDs, payment tokens or transaction IDs. Raw synthetic responses and irreversible action fences remain in private SQLite journals under `var/private/payluk/` (Git-ignored).

## Diagnostic design

- `scripts/probe_payluk_claim.py`: prepare isolated fixtures, attempt early/eligible claims, observe status/history, or run a separate dispute control.
- `api/infrastructure/payluk_claim_probe.py`: fixed staging origin, test-key validation, durable pre-dispatch SQLite fences, minimum seven-second spacing and no automatic financial retries. The GET claim is explicitly treated as a write. Each phase has at most one request. Ambiguous responses and process death require reconciliation.
- `scripts/report_payluk_claim_webhooks.py`: read-only inspection of already-authenticated encrypted callback records on the deployed API, matched by correlation digest. It issues no provider calls or financial changes.
- The diagnostic is packaged in the API image. It does not add an application endpoint, migration, queue task, buyer notification or seller button.
- A successful early claim prevents a later eligible-phase write; the operator can observe only. A disputed/closed escrow fails the local claim preflight.
- Synthetic profiles use `example.invalid`; payouts are disabled. The application database, orders, customer balances and live keys are not used. Test wallet top-ups are Payluk's sandbox-only operation.
- The observed verify response omits party IDs and confirms `isSeller=true` for the supplied seller actor. Binding also requires the exact probe-owned escrow ID/token/purpose, frozen terms and acknowledged funding by the probe-owned buyer. Unexpected supplied party IDs still fail.
- Payluk returned `paidAt` as Unix seconds. The diagnostic accepts explicit Unix seconds or timezone-aware ISO timestamps and records UTC; it never invents a clock.
- Manual signed-body imports require the existing Payluk HMAC/scope verifier. An imported payload is not proof that Payluk delivered a callback. `provider_webhook_delivery_proven` remains false until deployed transport/intake evidence is separately recorded.

## Continue the existing claim fixture

Keep the private journal and the same test credentials. Do not run `prepare` in a new journal to continue this experiment: that creates a new paidAt and restarts the waiting period.

With the current checkout and a private mode-600 configuration file containing `PAYLUK_SECRET_KEY` and `PAYLUK_PUBLIC_KEY`:

```sh
python3 scripts/probe_payluk_claim.py report --env-file var/private/payluk/claim-probe.env
python3 scripts/probe_payluk_claim.py observe --env-file var/private/payluk/claim-probe.env
```

**Historical eligible command, already executed on 11 December; do not repeat:**

```sh
python3 scripts/probe_payluk_claim.py eligible --env-file var/private/payluk/claim-probe.env --execute-sandbox-writes
```

The eligible command refuses to run early. It reads canonical state first, calls the claim endpoint once, then independently reads escrow, seller wallet and scoped credit history. An action acknowledgement is not treated as cash evidence. Inspect the final state, matching cash credit and callback timing. If it remains open, use `observe` later; do not claim again. If any response is uncertain, retain the journal and reconcile rather than deleting the fence.

For a fresh dispute control use a different journal/scenario:

```sh
python3 scripts/probe_payluk_claim.py prepare --scenario dispute --env-file var/private/payluk/claim-probe.env --execute-sandbox-writes
python3 scripts/probe_payluk_claim.py dispute --scenario dispute --env-file var/private/payluk/claim-probe.env --execute-sandbox-writes
```

The above dispute control has already been executed in this experiment. Use `report --scenario dispute` to view it without sending another dispute. No dispute resolution/refund/claim is automatically performed on that fixture.

## Correlate actual deployed webhook delivery

Once the new reporting script is available in the EC2 API image, from `/opt/martsplaza-integration` run:

```sh
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api venv/bin/python scripts/report_payluk_claim_webhooks.py --escrow-digest 0c2f5b6ef0ca511beb63e227db2b5e097bb69b2004a032a4d785ae46e74c4b3b --since 2026-12-10T10:20:00+00:00
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api venv/bin/python scripts/report_payluk_claim_webhooks.py --escrow-digest c6b7d061218b9aba346751f41d0541f2894b7903b1fca18d162552e4522f5e2f --since 2026-12-10T10:20:00+00:00
```

These digests identify only the isolated claim/dispute fixtures. Unmatched application bindings are expected: the escrows were not created for MartsPlaza orders. The report scans at most 2,000 recent escrow intakes and discloses truncation/decryption failures; an empty or incomplete scan is not proof of failed delivery. Do not reset the dashboard callback URL or weaken signature checks. No fabricated signed callback was sent in this experiment.

For the early rejected claim, no `escrow.claimed` callback is established or expected merely because a GET was attempted. For the dispute control, match `escrow.disputed`, its intake time and its OPENED/DISPUTED payload. Later, correlate eligible claim response, `escrow.claimed`, canonical closure/pending state and exact seller credit.

## State continuity

The downloadable private continuation bundle includes a consistent copy of both journals, the diagnostic source and redacted reports, but **no API keys**. Journals contain synthetic profile/reference data; keep the bundle private. Restore the journal files under the bundled `var/private/payluk/` directory with mode 600 and use the same current test credentials. The bundle can run with Python 3.12+ and httpx; it needs no application database. For example, install `httpx==0.28.1` in a dedicated virtual environment and run the bundled script from its root.

Before recreating a container or cloud workspace, preserve the journal outside that instance. Losing a journal must never be handled by replaying claims blindly. Public redacted reports cannot restore the private action fence or payment token.

## Completion criteria still outstanding

1. Automatic closure and matching seller credit are verified in the sandbox. Buyer notice and its start timestamp remain unverified.
2. Deployed signed webhook evidence correlated with those exact state transitions.
3. If an actual pending response window exists, a dispute raised during it preventing release. The separate current dispute control establishes normal dispute behaviour only.
4. Map the observed contract to the agreed product policy before enabling customer-facing notices or a seller-request button. Sandbox observations alone do not establish live policy parity.

## Current EC2 callback check without deploying the new scripts

This uses only the already deployed intake model and decryption helper. It reads
stored test `escrow.claimed` rows since 11 December at 12:40 UTC, filters to this
fixture's one-way token digest and prints statuses/times only. It does not replay
a callback or request another claim. From `/opt/martsplaza-integration`:

```sh
docker compose --env-file .env.integration -f compose.integration.yaml exec -T api venv/bin/python -c 'import json,hashlib; import api.v1.database.registry; from datetime import datetime,timezone; from sqlalchemy import select; from api.v1.database.db import SessionLocal; from api.v1.utils.config import settings as s; from api.infrastructure.payluk_models import PaylukWebhookIntake as I; from api.infrastructure.payluk_persistence import read_notification; db=SessionLocal(); rows=[(r,json.loads(read_notification(r,s))) for r in db.scalars(select(I).where(I.environment=="test",I.merchant_id==s.PAYLUK_MERCHANT_ID,I.event=="escrow.claimed",I.created_at>=datetime(2026,12,11,12,40,tzinfo=timezone.utc)).order_by(I.created_at.desc()).limit(100))]; print(json.dumps([{"event":r.event,"received_at":r.created_at.isoformat(),"intake_state":r.state,"escrow_state":p.get("data",{}).get("state"),"escrow_status":p.get("data",{}).get("status"),"duplicates":r.duplicates} for r,p in rows if hashlib.sha256(p.get("data",{}).get("paymentToken","").encode()).hexdigest()=="0c2f5b6ef0ca511beb63e227db2b5e097bb69b2004a032a4d785ae46e74c4b3b"],indent=2)); db.close()'
```

An empty result means no matching row was returned by this bounded check; it does
not establish provider non-delivery. Keep authentication and financial safeguards
in place while inspecting any corresponding HTTP logs.

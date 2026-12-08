# Database activity and browser polling — 8 December 2026

## Incident and scope

The deployed Neon endpoint rejected connections with “Your account or project has exceeded the quota.” The owner enabled paid billing. This review optimizes application activity; it does not change EC2, Neon billing controls, database credentials, financial policy or provider transaction execution.

The backend checkout is based on ad4fb05. The frontend includes the owner's 196a0de payout fee presentation commit, fast-forwarded before final validation. The owner's UI changes are preserved.

## Findings and changes

| Source | Previous behaviour | Implemented behaviour |
| --- | --- | --- |
| Outbox publisher | Five independent lanes each read PostgreSQL every second, even empty | Exponential idle/error backoff per lane. Critical and dialogue default to a two-second ceiling; notification/search/dead-letter lanes to ten seconds. Successful work restores the normal one-second interval. Durable outbox, locking, broker confirmations and replay are unchanged. |
| Deadline dispatcher | Empty deadline scan every second | Empty/error scans back off to ten seconds; promotion restores the configured active interval. Reservation/provider sweeps still run when due (with up to one loop's scheduling delay). |
| Search indexer | Empty projection scan every two seconds; backlog aggregate every loop | Empty/error scan backs off to ten seconds; successful indexing restores two seconds. Backlog aggregate runs on a configurable sixty-second cadence. |
| Background aggregates | Outbox/dialogue/finance/notification/Payluk aggregates every fifteen seconds | Separate sixty-second database-metrics cadence. Telemetry export interval remains unchanged. |
| Navigation badges | Several mounted nav/sidebar components each owned polling observers; conversation list fetched up to fifty rows | One interval owner per tab (`UnreadPolling`), shared cache consumers, sixty-second intervals, one conversation row plus the existing global unread count. No conversation-history data is used for badge display. |
| Query cache | Zero default stale time, automatic query retries stacked on Axios' two transient GET retries | Thirty-second default freshness; default query retries disabled. Existing Axios bounded retries/session restoration remain. Order queries also remove their explicit extra retry layer. Mutations and their invalidations remain authoritative. |
| Frontend status polls | Most retained a fixed cadence after repeated failures | Shared `pollingInterval` backs off failures to 30–120 seconds; stops for unresolved 401/403. Successful reads restore normal cadence. Background polling is disabled; TanStack's online handling remains. |
| Payment status checks | `setInterval(async ...)` could overlap slow checks; refresh targeted all cached order details | Completion-based timeout, shared in-flight promise, visible/online automatic checks only, maximum six executed attempts, exact current-order detail refresh. No new payment submission retry. Existing order-detail read polling remains 4 seconds while payment is pending and 30 seconds otherwise. |

The active conversation remains at two seconds while a Marts reply is queued and ten seconds otherwise. Offer lists remain ten seconds, merchant/order status views generally thirty seconds. Buyer-wallet/refund-funding views poll at five seconds only while pending work exists. Financial amount/authorization checks remain server-side; cache data never authorizes spending or releasing funds.

One-second timers in order/payment views update local countdowns. They do not themselves fetch data or reload the document. No unconditional every-second page reload was found. Real document reloads versus API polling on the owner's browser still need a deployed capture if that symptom persists. Reopening/focusing DevTools can trigger stale-query focus refetches; the freshness window reduces unnecessary repeats without disabling legitimate refresh.

## Configuration

Integration/development environment examples include:

```dotenv
OUTBOX_IDLE_POLL_SECONDS=10
OUTBOX_INTERACTIVE_IDLE_POLL_SECONDS=2
SEARCH_IDLE_POLL_SECONDS=10
BACKGROUND_METRICS_INTERVAL_SECONDS=60
```

Active floors remain `OUTBOX_POLL_SECONDS=1` and `SEARCH_POLL_SECONDS=2`. A larger active interval takes precedence over a smaller idle ceiling. Development Compose exposes corresponding `MP_` settings. No existing host ports changed. Defaults keep heartbeat gaps below the existing thirty-second health threshold. The aggregate cadence affects monitoring freshness, not the provider's configured reconciliation intervals.

A deadline promoted after an idle interval can then wait for its publisher's next scan; consider both delays when tuning. Interactive/critical lanes use a smaller ceiling deliberately. This is bounded polling, not a database wake-up notification system.

## Cost interpretation

With one dispatcher/indexer, empty selection scans fall theoretically from approximately 6.5/second (five lanes, one deadline loop, half a search scan) to 1.5/second at the default idle ceilings, about 77% fewer. This excludes per-connection pre-pings, aggregate queries, reservations, provider sweeps and customer traffic; it is a configuration-derived estimate, not a production benchmark.

**These polls still keep Neon awake. Fewer queries do not imply 77% lower billing or scale-to-zero.** At an unchanged always-on 0.25 CU, compute remains approximately $19.35 per 730-hour month at the owner's displayed $0.106/CU-hour rate, plus storage/other charges. Watch actual CU-hours, average compute size and quota alerts in Neon. Disabling safety/reconciliation jobs to force suspension is not an acceptable optimization. Event-driven scheduling with a separate durable wake-up mechanism would be a distinct future design if scale-to-zero is required.

## Deployment and acceptance

1. Deploy the backend and frontend updates together. Recreate/restart dispatcher and indexer as well as the API/workers so they load the new settings. No schema migration is introduced by this optimization.
2. Check dispatcher/indexer health, then leave a visible signed-in browser tab idle for two minutes. Filter Network to `/api/v1/`; badges should each poll once a minute per tab, not once for every navigation component.
3. Open a conversation and send a message. Verify the queued reply appears, fresh offers load and no repeated read mutation is emitted while nothing changes.
4. Pay for a sandbox order and verify the status reaches paid. Exercise a slow provider response; no overlapping automatic sync requests should occur. No hidden-tab automatic payment sync should start; reopening the tab/manual refresh can resume checks. In-flight requests are allowed to finish.
5. Verify orders, payouts, disputes, shipping tracking and search updates remain timely. Do not submit real-money actions just to measure polling.
6. Compare equivalent idle/active periods in Neon Query Insights and CU-hour charts. Record actual query frequency and compute, not just browser request counts. Never reset shared database statistics to obtain a baseline.
7. If the browser still reloads, capture request **Type**, URL path, status, interval and **Initiator** (without tokens/cookies). A `document` request is navigation; `fetch`/`xhr` is a data refresh; `?_rsc=` is Next's server component request. Test one tab first because each tab has its own polling owner.

Local acceptance and deployment limitations are recorded in the implementation evidence. EC2/Neon behaviour after deployment remains pending; no cost savings have been claimed as measured.

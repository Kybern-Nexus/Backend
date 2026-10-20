# D-01 identity, guest continuity and store ownership

Date: 2026-10-20 UTC. Result: verified locally across Backend and Frontend.
Exact working-tree source: [SHA-256 manifest](d-01-source-snapshot.json).
Local running services: [service record](d-01-services.txt).
Contract: [browser auth v0.3.0](../../security/browser-auth-v0.3.0.md).
No production deployment, GitHub push or remote workflow execution is claimed.

## Acceptance

1. **Passed — cookie sessions and explicit cutover.** Registered cookie-only
   auth router replaces legacy bearer endpoints. Signed minimal access JWTs and
   independent opaque refresh credentials use HTTP-only cookies; PostgreSQL is
   authoritative. Transactional family locking/rotation and strict consumed-token
   replay revocation are covered, including concurrent and expired-consumed
   replay. CSRF binds to the session/preauth context and exact Origin/Referer.
   Database or sign-in limiter outages fail closed, response bodies omit submitted
   validation inputs/secrets, auth request bodies are bounded, and private
   responses prohibit shared caching. Defaults and environment-specific cookie
   attributes are explicit in the contract.
2. **Passed — continuity, security changes and browser/realtime boundaries.**
   Google state is database-backed, browser-bound and single-use, with PKCE,
   nonce and SDK identity verification. Matching email never links automatically;
   callback URLs contain no tokens. Guest claim/cart transfer and session creation
   form one transaction; stale claimed credentials fail and rollback preserves
   state. Verification/reset links are single-use digests. Logout, password reset,
   suspension and role/security changes revoke sessions. The PostgreSQL trigger
   prevents reactivation restoring a revoked family; authentication age survives
   role rotation. WebSockets check origin, URL ownership and current revocation.
   Browser and SSR use cookie transport, never bearer/localStorage credentials;
   browser Web Locks coordinate refresh across tabs without a replay grace window.
3. **Passed — store ownership and public identity.** Owner-locked creation and a
   partial unique database index enforce one current store per merchant. Other
   merchants cannot edit it; owner payloads cannot self-set verification or bypass
   suspension. A public projection excludes private owner identity and includes
   hours/timezone, explicit manual presence and verification state/defaults.

## Commands and results

Environment: managed cloud `/workspace`, Python 3.14.8, Node 24.22.0,
Next 16.4.2, Playwright 1.64.1/system Chromium. Verification uses dedicated
`backend_verify`, Redis DB15, UUID-scoped RabbitMQ queues under
`martsplaza_verify`, and synthetic accounts only. Provider requests are blocked.

- Backend: `.venv/bin/python scripts/run_local_broker_verification.py` —
  **112 passed, zero skipped**, 33.87s. Includes real PostgreSQL, Redis Lua
  429/Retry-After and Redis-failure denial, HTTP/OAuth-adapter/recovery/cart/store/
  WebSocket tests and the existing real broker/subprocess worker checks. SMTP
  failure returns the same acknowledgement for known/unknown accounts.
- Frontend: `npm run build -- --webpack` — production compilation, TypeScript,
  page generation and standalone output passed. Node 24 selected through PATH;
  cloud CA preserved with NODE_EXTRA_CA_CERTS. Default host Turbopack could not
  bind its internal socket under this sandbox; webpack is the verified host
  builder. The canonical Dockerfile still uses Next's default build command.
- `MARTSPLAZA_BROWSER_INTEGRATION=1
  PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e` —
  **4 passed**, 16.5s against the real isolated API through the Next proxy:
  HttpOnly/JavaScript inaccessibility, private bodies, hostile-origin CSRF,
  logout, one refresh across two tabs, suspension, merchant SSR authorization
  and real Redis rate-limit Retry-After preservation through the frontend proxy.
- `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e` —
  **3 baseline browser checks passed**, 9.3s with unauthorized API fixtures.
- `npm run type-check` passed. `npm run lint:baseline` passed with **18 existing
  errors and 2 warnings**. Two resolved warning allowances were removed; full
  lint is still failing and no new allowance was added.
- Fresh UUID-named scratch database: `alembic upgrade head`,
  `alembic downgrade d53e8f2190b4`, `alembic upgrade head` all passed;
  version `b97c2365d4f8` and revocation trigger verified. Scratch database dropped.
  An initial cleanup needed an explicit connection close; the full rehearsal
  was rerun successfully with cleanup. No development data/volumes were deleted.
- Compose migration completed on the normal local development database at
  `b97c2365d4f8`; API, worker, dispatcher and frontend recreated together.
  Backend source-only image refresh validated every installed runtime lock pin;
  final runtime was flattened for this VFS host. Frontend runtime image received
  the verified webpack standalone/static/public output and was also flattened.
  These are local source/runtime refreshes, not new canonical clean Docker builds.
- Final API container matched **33 changed/new backend source files** by SHA-256.
  Frontend container BUILD_ID matched the tested production build. Final Docker
  frontend proxy smoke passed CSRF/HttpOnly/preauth issuance, anonymous session
  rejection, private caching, real rate-limit Retry-After propagation and
  CSRF-protected POST logout without printing
  cookies/tokens or using real accounts.
- `.venv/bin/python ops/verify_dev_stack.py` passed: API/frontend/Grafana health,
  unauthorized admin denial, Elasticsearch create/write/read, OTLP acceptance
  and Collector-to-Tempo trace export. Initial search allocation timed out under
  the host's disk watermark; removing obsolete task images/build caches resolved
  it without weakening Elasticsearch thresholds.
- Selected Ruff F401/F821 checks and both repository whitespace checks passed.
  Tracker generator/check results are recorded alongside the completion entry.

## Local resource finding

The long-running old 256-MiB Tempo container had accumulated 319 restarts before
this check. The first attempt to retain 256 MiB with Go heap limits still OOMed.
The final dev cap is 512 MiB, GOMEMLIMIT=320MiB, GOGC=50, GOMAXPROCS=2, all Go
settings configurable. Its recreated container had zero restarts during final
checks, readiness and trace export passed, and the cgroup's historical OOM-kill
counter stayed at 333 after the successful sizing change. Full-profile configured
limits total 5920 MiB including migration. This short observation is not a
sustained-load/capacity result; R-02 remains pending. VFS disk headroom must be
checked before subsequent builds; remove only disposable task artifacts.

## Limits and next work

Live Google authorization and SMTP delivery were not exercised; adapters are
covered with synthetic provider responses and provider calls are prohibited in
verification. Production callback registration, TLS/ingress/WebSocket upgrades,
trusted edge client limits, CSP/independent assessment, capacity and release gates
still require their own evidence. Email acknowledgement never promises delivery;
durable notifications remain E-05. Legacy Redis-only carts are not imported in this direct cutover. Legacy cart
price fields are not authoritative checkout terms; C-01 replaces them. The current store identity is the foundation,
not the full storefront/catalog UI. D-02 must resolve DEC-02 quantity/precision
rules before implementing shared variant/unit stock. None of these later modules
is marked complete by D-01.

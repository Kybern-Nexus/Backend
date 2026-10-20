# Verification harness

Updated 2026-10-20. This is an engineering foundation, not product acceptance or
security clearance. New feature slices must add their own meaningful tests.

## Backend

Use the project Python runtime from the backend repository:

```sh
.venv/bin/python scripts/run_verification.py
.venv/bin/python scripts/run_verification.py --integration
```

Without `--integration`, PostgreSQL/Redis cases are deliberately skipped. The
integration command must pass without skips in CI. It requires a separately
migrated `backend_verify` database and Redis on loopback, dedicated database 15.
The runner never creates/drops a database and never runs migrations automatically.
Use disposable credentials for local integration preparation; do not point the
suite at the normal development database. CI creates fresh service containers,
applies migrations and supplies `TEST_DB_PASSWORD=ci_only` before verification.

Overrides: `TEST_DB_HOST` (loopback only), `TEST_DB_PORT`, `TEST_DB_USER`,
`TEST_DB_PASSWORD`, `TEST_REDIS_URL` (loopback, `/15`, no query/fragment).
The database name is fixed. Ordinary `DB_*`/provider credentials are not inherited
by the verification runner. Pytest's `verification/conftest.py` installs synthetic
configuration before application imports. Direct legacy test directories do not
have these guarantees; use the runner until those suites are triaged.

PostgreSQL fixtures wrap test work in rollback/savepoints. Redis cleanup deletes
only cart keys captured from that test's writes; it does not flush the database.
Tests must mock provider adapters. Autouse tripwires reject current requests/SMTP
calls, including swallowed email attempts. These are not a universal OS network
firewall; new SDKs need equivalent adapter isolation, and a loopback tunnel to a
real service remains unsafe. Use dedicated test credentials and containers.

`controlled_clock` supplies deterministic UTC time and advance without sleeps.
Future expiry/session/deadline logic should receive a clock dependency rather than
wall-clock sleeps. Existing production clocks are not globally replaced.
`hostile_principals` provides synthetic cross-store identities for authorization
matrices; existing database fixtures create real independent UUID subjects.

## Frontend/browser

Use Node 24.22.0 and the lockfile:

```sh
npm ci
npx playwright install chromium
npm run build
npm run test:e2e
npm run type-check
npm run lint:baseline
```

CI installs Chromium plus OS dependencies. Where a compatible system Chromium is
already supplied, use `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium`.
The harness starts its own production frontend at fixed loopback port 3011 and
refuses to reuse an existing server. It does not connect to a live backend/account.
API requests receive synthetic unauthorized fixtures; nonlocal browser requests
are blocked. Each browser context is isolated; controlled browser time supports
expiry scenarios. Server-side outbound isolation is not a general firewall.

Baseline checks render login, exercise the real form's unauthorized response, and
advance browser time. They do not prove backend authorization, token refresh,
HTTP-only cookies, CSRF or guest continuity. D-01 adds real identity checks under
[browser auth v0.3.0](../security/browser-auth-v0.3.0.md).

Screenshots/traces are off by default; browser output directories are ignored.
Do not attach real credentials, private page bodies or cookies to CI artifacts.
Jest excludes `e2e/`; an empty Jest run remains no evidence of coverage.
Full lint still has 13 known errors and 1 warning; baseline guard must not gain
allowances silently. Production build and TypeScript remain independent gates.

See [threat model](../security/threat-model-v0.1.0.md) for open security work and
[findings](findings.md) for legacy/supply-chain gaps. No branch protection, remote
workflow run or independent assessment is established by local harness success.

F-04 adds isolated real RabbitMQ/subprocess worker checks. Local setup uses
`python scripts/run_local_broker_verification.py`; CI supplies a loopback
`TEST_BROKER_URL` under vhost `martsplaza_verify` and runs the verification runner
with `--broker`. It includes integration automatically. No broker tests means
those cases are deliberately skipped, never counted as successful live delivery.

## D-01 real browser identity

Set `MARTSPLAZA_BROWSER_INTEGRATION=1` for the frontend Playwright command. The
harness starts the real backend on 8011 and frontend on 3011. Backend settings
are isolated to `backend_verify` and Redis DB15; provider calls are forbidden.
UUID-scoped synthetic buyer/merchant accounts are seeded and removed afterward.
It exercises actual cookie issuance and JavaScript inaccessibility, CSRF, logout,
cross-tab refresh, suspension and server-rendered merchant access. OAuth exchange
and email delivery contracts are covered by HTTP integration with fake provider
adapters, never real credentials. On the restricted cloud host build with
`npm run build -- --webpack`; Next's default Turbopack host socket is restricted.
Traces/screenshots stay disabled. See the D-01 evidence report for exact results.

D-02 adds catalog tests for fractional/whole-item quantities, explicit conversion,
publication/private minima, lost-response idempotency, immutable stock history,
external-sale provenance and competing real PostgreSQL stock updates. The real
browser suite includes draft → variant → restock → publication → external sale
and a lost committed response followed by inventory refetch/retry. The browser
fixture removes only its UUID-scoped catalog/store/users after the run.

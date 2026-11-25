# Deployment-gate review and explicit Google linking

Date: 25 November 2026. Baselines: Backend `4b3a202`, Frontend `72450b8`.
Scope: original review issue 7 (deployment validation), plus the owner's explicit
Google linking decision made when the restored checks exposed its policy conflict.

Current outcome: both development pipelines and deployments passed. Backend
`28dc690` is deployed on EC2; Frontend `5ae98e6` is deployed on Cloudflare. The
final hosted acceptance and public HTTP checks are recorded at the end of this
document; earlier failed attempts remain recorded for traceability.

## Implemented boundaries

See [the pipeline guide](../../security/devsecops-pipeline-2026-11-25.md) and
[the Google linking guide](../../security/google-explicit-linking.md). Deployment
cannot bypass same-workflow verification/security/history scanning. Backend
publication happens only after image scanning and native/non-root checks; rollout
uses the scanned digest, waits for migration/service health, persists the healthy
digest and cleans temporary SSH material even on failure. Cloudflare publication
requires the same quality/security gates. Every action uses the current official
stable release's immutable commit, verified on this date.

No real provider transaction, withdrawal, refund, courier dispatch or live OAuth
account consent was executed by this review. Provider operations in verification
are simulated; the broker/database/search/browser portions use real local services.
The Shipbubble unsigned-simulator finding remains E-T02-010, not a passed callback.

## Validation recorded so far

- actionlint v1.7.12 and immutable-action parser: both workflows pass.
- Backend workflow/scanner/Payluk transport regression suite, including real shell-output and atomic env-update failure checks: **77 passed**.
- Both dependency audits: **zero known vulnerabilities** after patched locks.
- Both complete-history secret scans: **zero unreviewed findings**, with leaking,
  clean and removed-history canaries passing. The 34 reviewed backend findings
  were vendor documentation examples and replacement placeholders; exact historical
  fingerprints only were added. No broad path/rule exclusions were introduced.
- CycloneDX backend and frontend dependency SBOM generation exercised locally.
- A scan of the **older** `martsplaza-backend:dev` image was correctly blocked
  (187 high, 8 critical, 21 unknown). This is a rejection control, not clearance
  of the new image. The newly built candidate must pass the hosted image gate.
- Google linking and existing identity HTTP checks: **38 passed**; follow-up
  concurrency and populated-downgrade checks also pass in the final **141-test**
  focused remediation suite (including the twelve initial explicit-link cases).
- Frontend Node checks: **40 passed**; lint is clean with an empty baseline;
  TypeScript, Next and Vinext builds pass.
- Production Next/Chromium baseline plus explicit link/safe-failure/cancel flows:
  **9 passed**. Browser API responses are synthetic fixtures; backend linking
  ownership/transaction checks use real isolated PostgreSQL separately.

## Broader suite and environment

The first broad run was interrupted after identifying stale expectations and
pre-existing data in the shared verification DB. Its failures were not accepted
or suppressed. Repeated ledger/promotion assertions still expected the retired 3%
commission; they now assert the approved 5% and retain money/basis conservation.
The notification journey now uses a quoted MartsPlaza delivery basket rather
than bypassing pricing with deferred merchant delivery. A Payluk client regression
shortened Retry-After=120 to 15 seconds; it now preserves the provider interval.
The withdrawal wire test now requires an exact numeric NGN amount, as the provider
schema specifies, instead of a JSON string. No payout amount or financial policy
was changed for that test.

The final broad run uses a newly created task-owned PostgreSQL container on
loopback 55440 and a freshly migrated `backend_verify` database. It does not touch
application data or the separate Shipbubble acceptance database. Existing local
RabbitMQ has a task-owned user confined to the verification vhost. Test queue names
are unique per run; Mailpit and the real local Elasticsearch are used.

Local workspace disk pressure caused search allocation failures and a browser
output-directory failure; those were environment failures, not passing tests.
An extra task-owned Elasticsearch container was removed. Ignored frontend packages
were moved to `/tmp` with a proper node_modules symlink to release disk space.
For the local verification run only, Elasticsearch transient disk headroom was
set to low=2GB/high=1GB/flood=512MB and the prior settings saved for restoration.
No application/production search settings or source timeout were relaxed.
Fresh search/discovery allocation and rehydration checks then passed (2 tests).

The complete backend/broker run finished with **2,329 passed, 11 failed and
3 explicit opt-in skips** in 23m21s. Every failed category was attended to. The
final focused **141-test** real-service remediation run passes, together with
**77** workflow/scanner/transport checks. In addition to the changes above:

- HTTP test apps now own and close their real Redis clients in their ASGI lifespan;
  rate/CSRF protections remain active. This resolves cross-loop fixture failures.
- Alembic preserves existing loggers, and application logging explicitly re-enables
  its diagnostic/server loggers. Migration setup no longer silently disables
  later request and private-canary telemetry.
- Store-logo extraction accepts only configured media/frontend origins, while
  retaining exact owned/public asset checks. The foreign-origin test remains a
  rejection assertion; it was not loosened.
- The canonical commission read test now includes the existing explicit zero
  waived-commission field; provider-write=false and exact amount checks remain.
- The workflow checker distinguishes GitHub secret contexts from Python's
  ephemeral `secrets.token_urlsafe` generator. It tests whitespace/bracket forms
  rather than falsely rejecting that safe generator.

The final full rerun is assigned to the required hosted verification gate;
hosted build/image/push/deploy acceptance is not yet asserted. R-03
remains in progress; a valid workflow file does not certify branch protection,
production disaster recovery, live provider acceptance or independent assessment.


The owner supplied the EC2 ED25519 **public** host key from their trusted terminal.
It is versioned as `ops/deploy/ec2-host-key.pub`; its private-host comment is removed.
The SSH private credential remains solely in GitHub Secrets. Strict known-host
verification and failure-path cleanup are part of the current workflow.

Local final focused command:

```sh
TEST_DB_PORT=55440 TEST_DB_PASSWORD=ci_only TEST_SEARCH_URL=http://127.0.0.1:9200 PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_google_linking.py verification/test_payluk_commissions.py verification/test_payout_execution.py verification/test_product_gallery.py verification/test_shipping_packing.py verification/test_shipping_tracking.py verification/test_telemetry.py verification/test_diagnostics.py verification/test_order_notifications.py verification/test_merchant_promotions.py --tb=short
```

Final displayed-account binding check: **13 Google-link tests pass**, including
a second-tab/account-context mismatch rejection; the email is carried automatically
from the server-provided form and is never used as caller-selected authority. The
rebuilt Next application and all **9 Chromium journeys** pass with that wire contract.


## First hosted run and real proxy correction

The initial backend run `45659333403` passed its hosted dependency audit and
history-secret checks, but failed service initialization before tests: GitHub's
runner did not interpret single-quoted multiword Docker health commands. Redis,
RabbitMQ and Elasticsearch health commands now use runner-supported double
quotes; Mailpit readiness was exercised locally and added. Build/deploy remained
blocked. This run is not a full-suite or deployment pass.

The first frontend run `45659585754` was cancelled before publication after
review found its cookie allowlist lacked the new linking credential. Both
`mp_dev_google_link` and `__Host-google_link` are now forwarded explicitly.
Ten production-Next tests pass, including a native HTTP test through the actual
frontend proxy, both cookie variants, private cache headers, Set-Cookie forwarding
and credential-free public image caching. Those requests are not page-intercepted.

An additional opt-in **real Next -> FastAPI -> isolated PostgreSQL** acceptance
passed in 5.88 seconds: the real callback-created challenge was recognized through
the proxy, password/CSRF confirmation attached the identity, new HttpOnly cookies
returned through the proxy, and a subsequent real session read identified the
same user. Only Google's upstream identity assertion was simulated; no Google
account consent or provider operation occurred.

```sh
TEST_DB_PORT=55440 TEST_DB_PASSWORD=ci_only MARTSPLAZA_GOOGLE_LINK_PROXY=1 MARTSPLAZA_NODE_BINARY=/workspace/.tools/node-v24.22.0-linux-x64/bin/node PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_google_linking.py::test_real_next_proxy_completes_the_database_backed_link_and_cookie_session --tb=short
```

This cross-repository test is opt-in because hosted repository checkouts do not
contain the private sibling repository. It was run locally, not silently assumed
passed from mocks. Frontend CI includes the native proxy contract and backend CI
includes the thirteen database-backed linking cases. Corrected hosted runs remain
required before recording deployment acceptance.


## Hosted corrected runs

Frontend `5ae98e6`, run `45661726711`, passed verification (including ten browser
cases), dependency audit, complete-history scan, Vinext bundle build, both
Cloudflare publications and the development HTTP smoke check.

Backend `822036d`, run `45661690830`, initialized all services, passed static
security analysis, tracker validation, fresh migrations, dependency/SBOM and
history-secret gates. Its full suite recorded **2,349 passed, 1 failed, 4 opt-in
skips** in 13m01s. The remaining failure was the purchase-review multipart HTTP
fixture sharing a Redis client from another event loop. That test now uses the
same real, ASGI-lifespan-owned Redis fixture as the other HTTP contracts; its
cookie, CSRF, multipart-image and public-image assertions are unchanged. The
focused case passes locally. Build and deployment stayed blocked on that failed
verification job. A fresh hosted full run is required after this correction.

## Final hosted verification

Backend `5505b76`, [run `45665351461`](https://github.com/Kybern-Nexus/Backend/actions/runs/45665351461),
passed the complete PostgreSQL/Redis/RabbitMQ/Elasticsearch/Mailpit verification:
**2,350 passed, 4 explicit opt-in skips in 9m42.85s**. Static analysis, fresh
migrations, tracker validation, dependency/SBOM and complete-history secret gates
also passed. The four opt-in skips do not constitute provider-live acceptance;
the separate real frontend-proxy linking acceptance is recorded above.

The candidate built, passed non-root/native-library checks and the actual Trivy
policy, and was published as digest
`sha256:e272774b831a45dc28ede650944830fa49706b33b1edd630d7a7c17bd86963a2`.
EC2 strict host-key verification succeeded, but rollout stopped before Compose:
GitHub suppressed the full image job output as potentially secret because it
contained the registry username. The empty argument reached the remote shell;
no application container was replaced. This run is not deployment acceptance.

The corrected workflow exports only the validated `sha256` digest across jobs,
reconstructs the fixed repository reference in the deployment job and rejects
empty/malformed values before any SSH or file transfer. All **29** workflow
contracts pass, including real shell execution with a username-free output and
three invalid-digest cases proving neither SSH nor SCP is invoked. Hosted rollout
acceptance remains pending the corrected run.

## Completed corrected rollout

Backend `28dc690f163dfa9bc302b02b75dcf9b01d85c626`,
[run `45671090338`](https://github.com/Kybern-Nexus/Backend/actions/runs/45671090338),
passed every job:

- Complete backend/broker suite: **2,353 passed, 4 explicit opt-in skips in
  12m01.91s**, including the digest-only handoff and pre-SSH rejection cases.
- Static security analysis, tracker, fresh migrations, dependency audit/SBOM and
  complete-history secret scan passed.
- Candidate native-library/non-root/no-installer checks passed. Trivy reported
  `status=clean`, an empty policy-severity map and `end_of_life_os=false`.
- The scanned image was published and deployed as
  `ifeoluwashola/martsplaza-backend@sha256:2b8e31fcfe47372977b481bb133f26b54cc0fce45a24d71170ef05ed011cdcbb`.
- Strict pinned-host SSH succeeded. The migration completed successfully, then
  API, worker pools, dispatcher and indexer reached healthy state. The rollout
  job succeeded, including atomic persistence of the deployed digest.

Public checks on 25 November 2026 after rollout:

| Request | Result |
| --- | --- |
| `https://api-dev.martsplaza.com/api/v1/auth/google/link/pending` | 200, `{"pending":false}`, `Cache-Control: no-store, private`, `Vary: Cookie, Origin` |
| `https://dev.martsplaza.com/api/v1/auth/google/link/pending` | 200, `{"pending":false}` through the actual frontend proxy |
| `https://dev.martsplaza.com/login` | 200 |

An initial workspace HTTP timeout was repeated after workspace recovery; the
successful public checks above are observed results, not inferred from Compose.
The task-owned PostgreSQL container and RabbitMQ user were removed; the prior
Elasticsearch settings were restored. Application data and the separate shipping
acceptance database were not removed.

This completes issue 7's scoped deployment-gate acceptance. R-03 still requires
its independent assessment and release dependencies. Real Google account consent,
review of identities linked under the old policy, organization branch-protection
settings and the separately recorded Shipbubble unsigned callbacks are not
certified by these results. A subsequent documentation-only commit records this
evidence; the accepted application/workflow revision is the exact SHA above.

## Seller-page Cloudflare runtime correction

The owner subsequently reported the deployed `/seller` screen with digest
`140521633`. A public request with a deliberately invalid synthetic session
cookie reproduced HTTP 500 with that exact digest; the same cookie through the
session API proxy returned the expected 401. No account credential was used.

Cloudflare's actual workerd runtime rejects `fetch(..., {redirect: 'error'})`
before making the API call. The session helper added during this review used
that Node-supported option. Its no-cookie path did not perform the fetch, which
explains why the earlier anonymous smoke check did not expose the defect.

Frontend `9e5a7ce` changes the option to `manual` while retaining rejection of
redirect responses, private caching and expected 401 handling. The new default
Node test runs the actual TypeScript transport in workerd against an isolated
upstream Worker, without external/provider calls. It fails with the former code
and passes signed-in, expired-cookie and hostile-redirect cases with the fix.
All **41** local Node tests, clean lint and TypeScript checks pass. Hosted run
`45695272253` and public expired-cookie acceptance are tracked separately below.

Frontend [run `45695272253`](https://github.com/Kybern-Nexus/Frontend/actions/runs/45695272253)
passed all jobs and deployed `9e5a7ce` to Cloudflare. Hosted acceptance includes
**41 Node tests** (including the actual workerd transport case), **10 Chromium
journeys**, lint, TypeScript, Next/Vinext builds, dependency/SBOM and complete-history
secret gates. Post-deployment public requests to `/seller`, separately carrying
synthetic `mp_dev_access` and `__Host-access` cookies, both returned HTTP 200 with
the session-recovery gate and without digest `140521633`. Before the fix, the
same invalid dev-cookie request returned HTTP 500 with that exact digest.
No real account or identity was changed by these checks.

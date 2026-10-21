# Store setup review corrections — 2026-10-21

Verified locally on incoming Backend 9169237 / Frontend e342519. Scope and exact
source are in [manifest](store-setup-source-snapshot.json). Fixes remain local until
this checkpoint is committed/pushed. Existing financial, launch and live Google
provider confirmation gates are unchanged.

- Preserved host defaults PostgreSQL5433/Redis6378, corrected internal targets to
 5432/6379, preserved all named volumes and service limits. Host examples/docs now
 match published ports. Containers still use internal service ports.
- Removed the public location key endpoint response and Docker build argument.
 Credentials are runtime server-only; URL/key are configurable. Authenticated
 same-origin adapter bounds provider time/response size, validates state input and
 normalizes names. Browser makes no direct provider call. Manual state/LGA entry
 works when the provider is unavailable; changing state clears stale LGA.
- Address composition validates 250-character limit before POST, with no truncation.
 Missing merchant access throws instead of falsely completing setup. The finished
 flag prevents the cleared draft triggering the new setup redirect. Image retries
 reuse the newly created store; existing owners can reopen the logo step. Skip
 persists the store without uploading. Ready-screen links use current inventory.
- Optional logos now use owner/cookie/CSRF-protected bounded managed WebP storage,
 replacing the unmounted legacy uploader. Store-owned media has nullable product
 scope; public reads require the current active store logo. Replacement/revocation,
 suspension and another merchant are checked. SQL store-delete cascade permits
 intentional owner-store cleanup. Downgrade refuses remaining logo rows rather
 than silently deleting merchant data; see development runbook.

Executed: full isolated broker/backend suite **212 passed (46.79s)**; existing eight
real-browser auth/catalog/conversation journeys passed in the full browser run;
the new onboarding test initially hit an ambiguous alert selector, corrected to
scope the page's own alert, then **passed (11.3s runner, 3.5s journey)** separately.
The journey uses real API/PostgreSQL/cookies, provider-outage fallback, stale-LGA
reset, rejected overlong address/no created store, valid store create, managed PNG
upload/WebP read and inventory navigation. No live location provider call is
claimed. The nine browser scenarios passed across those runs, not one clean full
nine-scenario run. Webpack build, type check and lint-baseline passed; known lint
allowances reduced from 13 errors/1 warning to 10 errors/1 warning. Full lint is
still not clean. Selected media Ruff F, Compose config and diff checks passed.
A fresh disposable database passed empty/head/P-01/head migration cycle and was
removed; isolated verification database upgraded. User database volumes untouched.

The app containers were stopped for host builds/tests and restored afterward to
their existing images; this is source verification, not a new runtime deployment.
The cloud's cumulative OOM-kill count rose 353 to 363 during this slice; exact
process attribution was not established. Resource/capacity issues LOCAL-01/R-02
remain open; do not interpret functional passes as load/capacity certification.
Tempo's added service-graph config is preserved; its earlier read-permission error
was fixed by the documented chmod command. Full service-graph metrics validation
and managed infrastructure rollout remain separate work.

D-01 store creation and D-03 managed image foundation are improved; this does not
complete E-03 merchant operations, a public storefront, orders or payments. The
tracker remains on P-01, with verified purchase/comparable sources still incomplete.

# R-01 first local candidate review — 8 November 2026

R-01 is **in progress**, not accepted or production ready. This record supplies
executed local checks, repaired findings and an explicit requirement gap. It does
not assert that every scenario is complete because a test suite passed.

## Candidate and environment

Backend application code: `f709c22` (unchanged throughout this review), plus the
Compose/logging/resource regression changes committed with this evidence.
Frontend initial ordered journeys: `9e402a2`; after the loading defect was found,
final targeted browser/build acceptance used the sources in `a092168`.
The [source snapshot](r-01-source-snapshot-2026-11-08.json) records exact revisions
and SHA-256 values for the changed functional sources, coverage map and locks.
The initial 33 journeys were **not** rerun wholesale after the presentation-only
fallback change; final affected-page, notification-navigation and SEO checks were
rerun against the rebuilt final frontend. Future guest implementation requires
fresh candidate acceptance, not reuse of these results as a blanket signoff.

Managed cloud, Python 3.14.8, pytest 9.1.1, FastAPI 0.149.0, SQLAlchemy 2.1.5,
Celery 5.6.3, Node 24.19.0, Next.js 16.4.2 and Chromium 154.0.8037.57. Database
checks used real local PostgreSQL `backend_verify`, Redis DB 15, real RabbitMQ
`martsplaza_verify` with unique verification queues, real Elasticsearch and local
Mailpit. Browser runs used a production webpack build, isolated API on 8011 and
frontend on 3011. Provider-facing money, carrier, email, push and model behaviour
was synthetic/local; no live partner acceptance or actual customer transaction
was performed. Host ports and persistent data volumes were preserved.

## Executed checks

Run database suites and browser suites sequentially; they share the isolated
verification database. Do not point these commands at production services.

| Check | Command / result |
| --- | --- |
| All backend tests including real broker/worker checks | `env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH .venv/bin/python scripts/run_local_broker_verification.py`: **1,214 passed, no skips**, 297.88 s. The runner privately loads only local broker configuration and prepares the dedicated verification vhost. |
| Initial complete ordered browser journeys | From Frontend, `MARTSPLAZA_BROWSER_INTEGRATION=1 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npx --no-install playwright test --config playwright.config.ts`: **33 passed**, 5.7 min, on `9e402a2`. Includes cookies, refresh/revocation/CSRF, store setup, shared stock, scoped conversation/offers, guest cart, checkout, pickup, cancellations, revised deals, refunds, reviews and session-MFA support. It does not include guest negotiation. |
| Final production build | `SITE_ORIGIN=http://127.0.0.1:3011 SITE_INDEXING_ENABLED=true API_INTERNAL_URL=http://127.0.0.1:8011 npm run build -- --webpack`: **passed** after the fallback repair. |
| Final real-API web quality | Common browser flag above plus `MARTSPLAZA_BROWSER_WEB=1 SITE_ORIGIN=http://127.0.0.1:3011 SITE_INDEXING_ENABLED=true`: **4 passed**, 50.9 s. Bounded feed/media test plus five views at 320, 390 and 1440 px. |
| Final inbox/push-preference/navigation journey | Common browser flag plus `MARTSPLAZA_BROWSER_NOTIFICATIONS=1` and the configured local site origin: **1 passed**, 19.5 s. Local controlled push behaviour is not real-device delivery acceptance. |
| Final SEO/private crawling | Common browser flag plus `MARTSPLAZA_BROWSER_SEO=1 SITE_ORIGIN=http://127.0.0.1:3011 SITE_INDEXING_ENABLED=true`: **2 passed**, 14.6 s. Store identity, canonical/indexing/sitemaps, public assets and private noindex boundaries. |
| Frontend static and policy checks | `npm run lint:baseline`: **lint clean, no allowances remain** before the final fallback edit; focused ESLint and Prettier passed after it. `node scripts/notification-links.test.mjs`, `node scripts/seo-config.test.mjs`, `node scripts/store-seo.test.mjs`: **2 + 3 + 3 passed**. |
| Coverage/trackers/static checks | `.venv/bin/python scripts/check_release_coverage.py --check`: **62 unique scenarios/invariants and valid executable references**, no acceptance inferred. Tracker generation/check, focused Ruff, formatting and whitespace checks passed. |

The final web run inspected 15 real views with no horizontal overflow and no
reported automated axe violations. Maximum observed CLS was approximately 0.0162;
the previously failing 320px bargaining view recorded CLS 0. These are local
observations, not deployed p75 LCP/INP/CLS or sustained-load evidence. Axe retained
manual/incomplete findings for `aria-prohibited-attr`, `color-contrast` and
`label-content-name-mismatch`; keyboard/screen-reader/theme/device review remains
open. No threshold or test flow was weakened to hide the loading defect.

## Findings and repairs

See [finding dispositions](../../readiness/r01-findings.md) and the generated
[scenario/invariant map](../../readiness/r01-coverage.md).

- Unbounded supporting-service logs filled the workspace. Approximately 5.2 GB
  of Docker JSON logs included 4.7 GB from RabbitMQ/Tempo. Added the existing
  three-10-MB-file, non-blocking logging policy to every Compose service and a
  regression asserting the bounds. Recreated the two heavy services, preserving
  named volumes, and recovered approximately 4.4 GB available disk. Other already
  running services pick up the policy on recreation; restart alone is insufficient.
  No database, media, Terraform state or search volume was deleted, and no search
  watermark was relaxed. This run used the original persistent search service.
- E-07's receiver cap increased total configured memory to 6,208 MiB. A 64 MiB
  receiver cap restores the existing six-GiB envelope; its actual readiness/probe
  checks passed. The six-GiB assertion remains intact.
- Adding 320px coverage exposed a conversation footer jump: observed CLS 0.124
  failed the existing 0.1 budget. Reused the approved workspace's heading,
  container and layout classes for the Suspense fallback, then rebuilt and reran
  the affected checks. No loaded-screen redesign or authority change was made.
- Main specification revenue text conflicted with the later owner-approved policy.
  It now links and reflects the approved 3% pre-promotion basis, proportional
  reversal and 30-day waiver; actual partner charges/taxes remain open.

## Requirement gap and readiness correction

**Guest negotiation and conversation/offer carry-over are missing.** Anonymous
conversation/negotiation endpoints still require `current_user`, and conversation
ownership is user-bound. Guest-cart linking cannot satisfy BUY-01/BUY-02/MP-01.
Do not remove authorization as a shortcut: implement the owned guest lifecycle,
claim, expiry, store isolation and concurrent/replayed sign-in behaviours listed
in the findings document.

D-01's previously passed guest-linking criterion is corrected to pending and its
status to implemented. Verified prerequisites are required by the tracker, so
D-02/D-03/D-04/P-01/P-02/P-03/E-01 also become implemented while retaining their
own passing evidence. Their feature code is not removed or declared broken;
this fixes an overly broad readiness claim. R-01 criterion 1 remains pending.

## Next acceptance

Implement and verify the missing guest feature, then rerun candidate acceptance.
Follow the [partner plan](../../readiness/partner-acceptance-plan.md) when the
owner's accounts are ready. Payluk funding/custody/item holds/refunds/withdrawals,
GIGL Akure serviceability/evidence, actual model quality/cost, SMTP sender/domain,
real-device push, manual accessibility and deployed cache/performance acceptance
remain explicit. Sponsored placement is not implemented and launch timing is
undecided; isolation checks do not prove ad labelling/display behaviour.

Criteria 2 evidence is attached for this first local review; criterion 3 stays
pending until actual partner behaviour is accepted. This evidence does not close
DEC-01/DEC-03/DEC-07/DEC-10/DEC-11 or authorize production launch/real-fund tests.

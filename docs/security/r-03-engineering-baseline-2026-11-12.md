# R-03 engineering security baseline — 2026-11-12

Scope: dependency advisories, dependency CI enforcement and the public-image
parser boundary. This is an engineering review of the current candidate, not an
independent assessment or a claim of OWASP ASVS conformance. R-01 and DEC-07
release dependencies remain open; R-02's deployed capacity/SLO gates are retained.

## Findings and disposition

| Finding | Disposition | Evidence / next action |
| --- | --- | --- |
| R03-S01: Pillow 12.3.0 has 40 reported advisory records | Fixed: Pillow 13.0.0; all existing dependency hashes regenerated, only targeted package versions changed | Public uploads now pass JPEG/PNG/WebP directly to `Image.open`; unsupported TIFF metadata is never parsed. A parser tripwire regression verifies this, beyond rejecting a file after parsing. Not every advisory is necessarily reachable through this application's accepted formats. |
| R03-S02: oauthlib 4.0.0 and pyasn1 0.6.4 | Fixed: oauthlib 4.0.1, pyasn1 0.6.5 | Five advisory records removed; runtime and development locks stay consistent. OAuth provider acceptance remains separate from package remediation. |
| R03-S03: follow-redirects 1.16.1 via Axios | Fixed: follow-redirects 1.16.3, Axios 1.21.1 | GHSA-mrwp-f3q8-3g9p no longer reported; application exploitability was not established. Production JavaScript dependency scan is clean. |
| R03-S04: dependency audits did not gate build/publication | Fixed in both repository workflows | Read-only, secret-free dependency audit job; build requires verify and security. Python audit is strict and fails on any advisory/skip; JavaScript now also blocks low and moderate advisories following E-R03-002; all severities are retained in reports. Scanner failures fail the jobs. |
| R03-S05: low/moderate JavaScript development-tool findings | Resolved by E-R03-002 | Initial 25 affected entries represented three advisories: GHSA-gcqx-w48m-w2h4 (deepmerge), GHSA-3g3m-2fjr-6pw4 (glob), GHSA-g3hv-75wg-m249 (minimatch). Unused Jest was removed; TypeScript ESLint was patched, with a parser-scoped matcher replacement verified through its real project-service API. The full dependency tree now audits clean without ignoring advisories. |
| R03-S06: private catalog lookup existence signal before ownership | Fixed; E-R03-003 | Owner-scoped product/variant SQL lookups give consistent foreign/missing denials. Real signed-session public/private canaries, valid-CSRF foreign-write rejection and poisoned search-source checks verify the reviewed boundary. See the catalog assessment; independent review remains open. |
| R03-S07: inconsistent private conversation child-record denials | Fixed; E-R03-004 | Server-selected missing-resource labels preserve consistent foreign/missing denials for negotiations, offers, facts and reviews. Signed-session thread/model context isolation and command denials are covered; no unauthorized message or pricing access was demonstrated. |
| R03-S08: support-case denial-body existence signal | Fixed; E-R03-005 | Generic case and staff-access guards now share the denial message. Real signed-session bank canaries and actual staff MFA/assignment checks verify the reviewed boundary. No unauthorized bank or complaint-content access was demonstrated. |
| R03-S09: reserved diagnostic metadata bypass | Fixed; E-R03-006 | Middleware provenance and server-owned correlation prevent arbitrary log records from exporting private request/route canaries; malformed event types no longer break OTLP handling. |
| R03-S10: response-cache boundary variation/cookie policy | Fixed; E-R03-006 | Existing Vary/wildcard fields are preserved; new-cookie responses are private/no-store; cookie-free public caching remains available. Deployment cache acceptance remains separate. |
| R03-S11: normalized frontend API scope and error boundary | Fixed; E-R03-007 | Normalized/decoded target checks, fixed configuration/session errors and private location fallback; real SSR/cookie browser checks pass. |
| R03-S12: mutable upstream workflow actions | Fixed; E-R03-008 | Full commit references, YAML-aware check, hashed parser and weekly Dependabot. Local actionlint/CI regressions pass; hosted run, downloaded tools and repository protections remain separate. |
| R03-S13: obsolete credentials in backend Git history | Writable branches/cloud objects scrubbed; external cleanup pending; E-R03-009 | Authorized 13-branch atomic rewrite and zero-match object/history checks. Exact false positives only; GitHub retained copies and account-level revocation remain unconfirmed. |
| R03-S14: image reports did not block deployment | Local rebuilt candidates clean; hosted clearance pending; E-R03-009/E-R03-010 | Digest-specific scan rejects HIGH/CRITICAL/UNKNOWN and end-of-life OS. Existing cached image correctly blocks; rebuilt Linux amd64 candidates pass locally. Hosted/arm64 acceptance remains open; publication still precedes scan. |
| R03-S15: oversized runtime dependency/tooling surface and vulnerable base inventory | Fixed locally; E-R03-010 | Patched digest-pinned Alpine runtimes omit the builder compiler, unused system libpq and runtime installers. Both images scan clean; native DB/startup and browser checks pass. Hosted/other-architecture/independent acceptance remain open. |

The initial 25 affected entries were transitive reports, not 25 distinct vulnerabilities.
They are confined to the development tree in this scan: `npm audit --omit=dev`
reports zero findings. Development dependencies still execute during CI/builds;
the earlier runtime result did not dismiss the tooling findings; E-R03-002 records their remediation. Lower-severity
tracking follows the readiness contract; it is not an accepted security waiver.

## Repeatable audits

Backend audit tooling is isolated in `requirements-security.in/.txt` and is not
installed in the runtime image. Its lock has package hashes, just like the
application/development locks. Install it in a separate environment:

```sh
python -m venv .venv-security
.venv-security/bin/python -m pip install --require-hashes -r requirements-security.txt
.venv-security/bin/pip-audit -r requirements-dev.txt --require-hashes --disable-pip --strict --format json --output dependency-audit.json
```

The audit uses the exact full application/development lock without resolving
or installing application dependencies. The command exits nonzero on known
advisories or incomplete scanning. Do not ignore vulnerabilities automatically.
The frontend command and severity policy are documented in that repository's
`docs/security/dependency-scanning.md`. Both workflows retain package-only JSON
reports for 14 days, even on a failed scan. Reports must never contain `.env`,
application traces, chat, customer records or provider credentials.

## Still required

With the tracked tooling advisories remediated, review authentication, MFA,
CSRF, authorization/tenant boundaries, financial authority, model context,
search/public/cache/telemetry disclosure and webhook/replay controls against
the candidate and control/test map. Secret/history and container/base-image
scanning, immutable action pins, branch/environment protection, production
privileged roles/keys and independent assessment remain explicit work. Existing
image quickview and Sonar jobs do not establish those gates. Current dependency
results cannot establish application security or future advisory status.

## Validation

- Full backend/broker regression after dependency and parser changes:
  **1,365 passed in 447.71s**.
- Initial media/session checks, including the TIFF parser tripwire:
  **22 passed in 6.27s**.
- Exact hashed audit-tool lock installed successfully on Python 3.14.8;
  strict audit covered all **112** application/development packages with zero
  known advisories and zero skipped packages.
- Frontend Node 24.22.0: type check, production build and zero-baseline lint
  passed; three isolated browser smoke tests passed in **9.7s**.
- Smoke tests now use the approved handover's login wording and semantic labels.
  The failed-login test requires the inline main-form alert, preserves the 401,
  no-token-storage and no-navigation assertions, and does not infer real backend
  authorization from mocked API responses.
- Final three real-API browser journeys passed in **44.6s**: HTTP-only
  cookie/session/logout, registration/password-reset sign-in, and merchant store
  creation with a managed logo. These use isolated PostgreSQL, local application
  storage and synthetic accounts, not live Google or financial providers.
- Both workflow dependency gates, root lock consistency, targeted frontend
  ESLint/Prettier, backend installed-package compatibility, tracker/coverage,
  source hashes and whitespace checks passed. Actual hosted CI execution is
  still subject to GitHub runner/service availability after push.

## Development tooling follow-up (E-R03-002)

R03-S05 is resolved. Unused Jest was removed, actual Node tests are required in
CI, and the scoped TypeScript ESLint matcher replacement passed its real
project-service allowlist regression and clean-install/lint/types/build/browser
checks. The **full** npm audit now reports zero advisories. The CI threshold also
blocks low and moderate findings. See
`../implementation/evidence/r-03-tooling-remediation-2026-11-12.md` for exact
scope, reproduction and override removal conditions. The initial scan above is
historical evidence, not the current open-advisory count. Review the observed
ESLint 9 lifecycle deprecation with the supported Next toolchain before release;
a zero advisory count does not settle vendor support. Independent security and
privacy/authorization acceptance remain open.

## Conversation and Marts context follow-up (E-R03-004)

R03-S07 is resolved with consistent private child-record denials. Signed-session
checks preserve positive buyer/seller access, distinguish the same buyer's two
store threads, verify scoped prepared Marts input and reject nonparticipant
commands with genuine CSRF proof. Full backend/broker regression and the ordered
merchant/conversation browser flows pass. See
`r-03-conversation-boundaries-2026-11-12.md` for exact scope and remaining review.
The finding did not establish unauthorized access to chat content or prices;
independent and live-provider assessment remain open.

## Refund-bank and support follow-up (E-R03-005)

R03-S08 is resolved by consistent support-case denial messages. Signed-session
HTTP checks verify buyer-only masked bank visibility, absent provider tokens/full
account numbers, unrelated-account rejection and actual invited staff MFA plus
case assignment. Full backend/broker, focused payout/refund/support and real-API
support browser checks pass. See `r-03-financial-boundaries-2026-11-12.md` for
scope and limitations. No unauthorized bank or complaint-content access was
shown; live financial/provider and independent security acceptance remain open.

## Diagnostic export and response-cache follow-up (E-R03-006)

R03-S09/R03-S10 are resolved locally. Middleware provenance and server-owned
correlation block reserved log-field canaries; malformed events do not interrupt
OTLP handling. Private/new-cookie responses cannot retain a public cache policy,
existing variation is preserved and cookie-free public caching remains available.
Full backend/broker, focused SDK/cache and real-API cookie/browser checks pass.
See `r-03-diagnostic-cache-boundaries-2026-11-12.md` for exact scope. Deployed
collector/CDN, other payload/SSR/export and independent acceptance remain open.

## Frontend server-boundary follow-up (E-R03-007)

R03-S11 is resolved locally: URL namespace validation now follows normalization
and checks decoded paths. Configuration/session exceptions use fixed messages;
locations catches session failure and preserves a private response policy. 31
unit checks and two real-API cookie/SSR browser checks pass, with clean lint,
typecheck/build. See `r-03-frontend-boundaries-2026-11-12.md` for the reproduced
helper weakness and limits; no external route exploit or deployed CDN acceptance
is claimed. R-03 remains in progress.

## Workflow action and provider transport follow-up (E-R03-008)

Both workflows pin official action commits and reject mutable references through
a YAML parser. 46 focused CI/Gemini/SMTP/encrypted-push checks pass, with nine
DB cases explicitly excluded; actionlint and clean parser installation pass.
See `r-03-workflow-actions-2026-11-12.md` for exact scope and remaining controls.
No live provider, image/secret scan or independent assessment is claimed.

## Secret history and image follow-up (E-R03-009)

Owner-authorized credential removal rewrote all 13 backend branches and local
history; engineers must resynchronize. Reviewed non-secret fingerprints are the
only suppressions. Complete-history scans and actual synthetic canary pass;
44 focused checks and actionlint pass. Image vulnerabilities now block deployment,
including unfixed HIGH/CRITICAL and UNKNOWN/end-of-life results. The unlabelled
cached image is blocked and does not certify a candidate. See
`r-03-secret-image-review-2026-11-13.md` and
`credential-removal-2026-11-13.md` for explicit remaining account/GitHub/candidate
and independent acceptance work. R-03 is still in progress.

## Rebuilt runtime follow-up (E-R03-010)

Both Linux amd64 local candidates have zero reported image findings. Digest-pinned
patched bases and unused-tool removal retain the app dependency locks. Native
runtime/real DB/migration checks and two actual-container browser journeys pass;
44 CI/scanner checks pass. See `r-03-runtime-images-2026-11-13.md` for exact IDs,
frontend staged-build scope, VFS capacity limits and remaining hosted/arm64/
provider/independent gates. No launch clearance is implied.

## Local worker recovery follow-up (E-R03-011)

The E-R03-010 local worker issue is resolved: broker node restart retained its
volume; control ping, critical consumer and stable health pass. Thirteen isolated
broker checks pass, with no live providers or application code changes. See
`r-03-worker-recovery-2026-11-13.md` for scope; this is not hardened-image worker,
managed failover or independent launch acceptance.

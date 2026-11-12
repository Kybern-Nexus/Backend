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
| R03-S04: dependency audits did not gate build/publication | Fixed in both repository workflows | Read-only, secret-free dependency audit job; build requires verify and security. Python audit is strict and fails on any advisory/skip; JavaScript high/critical advisories block the gate, with all severities retained in reports. Scanner failures fail the jobs. |
| R03-S05: low/moderate JavaScript development-tool findings | Open, engineering/Codex remediation backlog | 25 affected package entries, covering three underlying advisories: GHSA-gcqx-w48m-w2h4 (deepmerge), GHSA-3g3m-2fjr-6pw4 (glob), GHSA-g3hv-75wg-m249 (minimatch). Compatibility-test patched tooling or reviewed replacements next, before closing R-03. Do not use forced major overrides or blanket exceptions. |

The 25 affected entries are transitive reports, not 25 distinct vulnerabilities.
They are confined to the development tree in this scan: `npm audit --omit=dev`
reports zero findings. Development dependencies still execute during CI/builds;
the runtime result does not dismiss the open tooling findings. Lower-severity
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

Complete the lower-severity tooling remediation; review authentication, MFA,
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

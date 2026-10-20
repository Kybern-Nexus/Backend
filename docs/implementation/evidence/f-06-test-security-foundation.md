# F-06 — isolated test and threat-model foundation

Recorded 2026-10-20. Owner: Codex (engineering implementer). Backend base
`7fb42bcdf4615d28ef47a76742b0f3f3c21ae0e1`; frontend base
`68d64aaa0e8a1db5d7114417641f09524236e92c`. Both working trees include the earlier
uncommitted F-02 work. Source hashes in `f-06-source-snapshot.json`; no push/deploy.

Environment: managed cloud, Python 3.14.8, Node 24.22.0, Playwright 1.64.1,
system Chromium, existing local isolated PostgreSQL and Redis DB15.

## Acceptance results

1. Synthetic pre-import settings and explicit integration opt-in, fixed database,
   loopback/Redis-DB15 guards, per-test PostgreSQL rollback and Redis owned-key
   cleanup are implemented. Controlled clocks and negative target tests pass.
   Current HTTP/email provider tripwires prevent unmocked provider operations.
2. Frontend/browser harness starts production frontend at loopback 3011, mocks
   unauthorized APIs, blocks external browser requests, and isolates contexts.
   Real login rendering and invalid-login UI handling pass; clock advancement
   passes without sleeping. Backend tests already exercise stranger ownership,
   forged/expired guest credentials, rollback and mismatched payments.
3. Initial threat model and provisional OWASP ASVS 5.0 Level 2 baseline recorded,
   with explicit work-package links and unresolved controls. Access/refresh token
   decision captured in browser-auth v0.2.0 and current spec references; D-01 has
   not been implemented and DEC-09 lifetime/topology details remain open.

## Verification executed

- `.venv/bin/python scripts/run_verification.py`: 30 passed, 10 intentionally
  skipped integration cases. No integration-completion claim from this run.
- `.venv/bin/python scripts/run_verification.py --integration`: **40 passed**, no
  skips after Redis cleanup/tripwire changes; local service network access allowed.
- Ruff formatting plus `.venv/bin/python -m ruff check verification/isolation.py verification/conftest.py verification/test_isolation.py scripts/run_verification.py --select F401,F821`: passed.
- Frontend `PATH=/tmp/martsplaza-node/node_modules/.bin:$PATH npm run build`: passed.
- Frontend `PATH=/tmp/martsplaza-node/node_modules/.bin:$PATH PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:e2e`:
  **3 passed**, production frontend build, real browser; no real provider/account.
- Frontend `PATH=/tmp/martsplaza-node/node_modules/.bin:$PATH npm run type-check`:
  route types and TypeScript passed.
- Frontend `PATH=/tmp/martsplaza-node/node_modules/.bin:$PATH npm run lint:baseline`:
  passed with unchanged 18 errors / 4 warnings, no added allowances.
- Python YAML parsing/assertions for both CI workflow structures and
  `build.needs == verify`: passed; not a remote workflow execution.
- `git diff --check` in both repos: passed.
- `.venv/bin/python scripts/update_implementation_tracker.py --check`: passed
  after attaching evidence and regenerating status.

Initial npm installation attempts could not write the default home cache; the
successful installs used `/tmp/martsplaza-npm-cache`. Playwright installed under
the host Node 24.19 with an engine warning; build/browser/type/lint verification
used the selected Node 24.22.0 runtime. Next generated `AGENTS.md` during local
server startup; its testing guide was read and production-mode testing selected.

## Limits

No ASVS conformance claim, complete auth/refresh/CSRF tests, cross-browser/device
matrix, independent penetration test, enforced action pins/scanners, fresh audit,
load/fault suite, new empty-database exercise or remote CI/deployment occurred.
Browser unauthorized responses are test doubles, not proof of backend cookie
security. Test guards cannot identify an intentionally configured loopback tunnel
to production; use dedicated service credentials. Provider requests/SMTP tripwires
cover current paths, not every possible SDK/network primitive. Open risks and
launch gates remain unchanged. F-03 is now ready for development services.

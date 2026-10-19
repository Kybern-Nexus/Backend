# Dependency upgrade — 2026-10-19

This change updates the existing application baseline, not the proposed marketplace
architecture. Product, inventory, payment, and PricePal redesigns remain separate.

## Selected versions

| Component | Previous | Selected |
| --- | --- | --- |
| Backend Python | 3.12.14 locally, 3.12 Docker series | 3.14.8 |
| FastAPI | 0.115.6 | 0.149.0 |
| Pydantic | 2.10.3 | 2.14.1 |
| SQLAlchemy | 2.0.36 | 2.1.5 |
| Redis Python client | 4.2.0rc1 | 8.1.0 |
| Alembic | 1.14.0 | 1.20.0 |
| Uvicorn | 0.32.1 | 0.54.0 |
| Frontend Node | 22 Docker series | 24.22.0 LTS |
| Next.js | 15.3.0 | 16.4.2 |
| React / React DOM | 19 range | 19.3.1 |
| TypeScript | 5 range | 6.0.3 |

Python 3.14 is a mature active-maintenance line; 3.15 had only recently released.
Node 24 is the selected LTS line. Core targets are stable releases rather than
canary/preview versions. Runtime and dependency pins are explicit in each repo.
The cloud's system Python/Node installations are not replaced globally: commands
must use the pinned project runtimes.

Release metadata checked on the change date:

- https://endoflife.date/python
- https://endoflife.date/nodejs
- https://pypi.org/pypi/fastapi/json
- https://registry.npmjs.org/next/16.4.2
- https://registry.npmjs.org/react/19.3.1

Both selected Python and Node Docker base-image manifests were verified. Full
Docker image builds were not performed in this verification pass.

## Backend changes

- `.python-version` selects 3.14.8; both Docker stages use
  `python:3.14.8-slim-bookworm`.
- Replace the manually maintained mixed direct/transitive package list with
  runtime and development inputs plus generated exact, SHA-256-hashed locks.
- Remove unused legacy dependencies and the unused `databases` import; the runtime
  uses SQLAlchemy sessions.
- Replace unmaintained Passlib usage with pwdlib. New passwords use Argon2id.
  Existing bcrypt hashes remain verifiable, including the former 72-byte truncation
  behaviour for long legacy passwords. No database password-hash rewrite occurs.
- Keep `fastapi-limiter==0.1.6`: the newer 0.2 line replaces its Redis-backed API.
  The retained stable API was verified against the updated Redis client. A future
  rate-limit redesign is distinct from silently changing authentication limits.
- Runtime installs exclude pytest/ruff and other development-only packages.

Regenerate with the selected interpreter and review the diff before adoption:

```sh
uv pip compile requirements.in --python .venv/bin/python --upgrade \
  --generate-hashes --no-emit-index-url --output-file requirements.txt
uv pip compile requirements-dev.in --python .venv/bin/python --upgrade \
  --generate-hashes --no-emit-index-url --output-file requirements-dev.txt
uv pip sync --python .venv/bin/python --require-hashes requirements-dev.txt
```

## Frontend changes

- `.node-version` / `.nvmrc`, package engines, and Docker select Node 24.22.0.
- Upgrade Next/React, keep framework and Next ESLint config versions aligned, and
  refresh compatible UI/tooling dependencies in the npm lockfile.
- TypeScript 6.0.3 fits the current TypeScript-ESLint supported range (`<6.1`). Do
  not force TypeScript 7 into this tooling graph without parser support.
- Replace removed `next lint` with ESLint flat configuration and a direct command.
  Do not disable the newly exposed React checks to make the report appear clean.
- Retain ESLint 9.39.5 for current Next plugin peer compatibility. ESLint 10 was
  checked but the React/import/accessibility plugins still exclude it. ESLint 9
  carries an upstream end-of-support warning; upgrading these tools together
  remains maintenance work.
- Remove the unused old database SDK/client and obsolete commented auth code.
  Existing upload functions already use the backend storage API.
- Add the missing direct `react-toastify` dependency; remove unused rating packages,
  the unused alternate MUI styling engine, and obsolete toast type stubs.
- Use `npm ci` in Docker and include `public` alongside standalone/static output.
- Generate route types before type-checking. Next updated JSX runtime/type includes.
- Keep Jest as a development dependency, exclude generated `.next` output, and
  remove its empty duplicate config. There are no frontend tests yet.

## Verification performed

| Check | Result |
| --- | --- |
| Backend dependency compatibility | Passed |
| Backend focused PostgreSQL/Redis/password checks | 13 passed on Python 3.14.8 |
| Fresh empty-database migration chain | Applied through `b91e2a7c604d` |
| Existing development database upgrade | Passed; same head |
| Backend live startup | Root, docs, OpenAPI, homepage returned 200 on port 8000 |
| Fresh frontend `npm ci` | Passed without legacy-peer/force install flags |
| Frontend route type generation and TypeScript | Passed on Node 24.22.0 |
| Next production build | Passed; existing routes generated |
| Standalone frontend startup/assets | Root, login, home, favicon, generated asset returned 200 on port 3000 |
| Frontend Jest command | No tests found; not a claim of test coverage |
| Python runtime dependency audit | No known vulnerabilities reported |
| npm production dependency audit | Zero reported vulnerabilities |
| Full npm tooling audit | 24 findings: 5 high, 19 moderate; development graph only |
| Frontend lint | 18 errors, 4 warnings; all 14 files with errors unchanged from original checkout |

Audit results are point-in-time findings, not a guarantee of future safety. The
remaining development advisories are inherited through tools including Next ESLint
and Jest. The underlying `braces` and `sprintf-js` advisories have no patched stable
release in the checked registry metadata. Automatic audit suggestions included
incompatible framework/tool downgrades; these were not applied.

Relevant upstream advisories:

- https://github.com/advisories/GHSA-vfj7-8cjw-p6xm
- https://github.com/advisories/GHSA-hp3w-g68c-fv3c

Stricter lint findings concern existing state-in-effect, purity, and component
creation patterns. They remain visible and must be addressed during frontend
maintenance/redesign. This upgrade does not validate complete buyer, merchant,
payment, email, upload, or Google-login journeys, and no live financial/email
provider operation was performed.

Secrets remain only in the ignored local environment file. Nothing is committed,
pushed, or deployed by this change.

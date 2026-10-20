# F-01 baseline and CI/security triage

Recorded 2026-10-19, managed cloud workspace `/workspace`. Owner: Codex (engineering
implementer). F-01 acceptance items 1–3 are satisfied by this baseline inventory,
CI review/fixes and actionable findings register. This is not release approval.

## Source and scope

Backend base: `882d4974d23011e09bd7b571461422192975ded7`.
Frontend base: `317eb5fe50c5b02c237075355c42f24db72caa5d`.
Both have pre-existing uncommitted changes. `f-01-source-snapshot.json` records
per-file SHA-256 for application, dependency, script and CI working-tree sources
and repository status paths. Documentation, ignored files, `.env*` and local
runtime artifacts are excluded from source hashing; no credential contents are
included. This report is evidence for the local working tree, not a commit or PR.

Existing changes include local PostgreSQL replacements for hosted database calls,
a guest-session migration, dependency/runtime upgrades, password compatibility,
frontend SDK removal, and the requirements/architecture/tracker documents. Those
are historical baseline work, not completion of future marketplace features.
See [prior verification](../../maintenance/dependencies-2026-10-19.md).

## Implemented

- Both GitHub workflows now have verification jobs before image builds: backend
  isolated PostgreSQL/Redis, migration and focused checks; frontend frozen install,
  lint regression check, TypeScript and production build.
- Backend `.env` credential artifact upload/download is removed entirely. CI uses
  disposable service credentials and no external integration secrets for verify.
- PR registry login removed; token defaults read-only; checkouts do not retain
  token credentials. Push-only Sonar/deployment conditions are single expressions.
  Existing deployment targets remain; this work does not publish or deploy.
- Informational Scout runs on trusted pushes without PR comment permissions.
  Enforced image/security gates remain explicit F-06 work.
- Both Docker contexts exclude environment secrets and local generated artifacts.
- Frontend lint regression checker preserves exact per-file/rule/severity counts
  and reports existing findings; changing any count requires review. It does not
  replace full lint or claim lint is clean.
- [Findings register](../findings.md) assigns follow-up work and responsible roles.

## Commands and results

Run from backend unless specified. Local runtimes: Python 3.14.8 and Node 24.22.0
(the selected Node binary directory is `/tmp/martsplaza-node/node_modules/.bin`).

| Check / exact command | Result |
| --- | --- |
| `.venv/bin/python -m pytest verification/test_passwords.py -q` | 3 passed |
| `DB_NAME=backend_verify .venv/bin/python -m pytest verification -q --tb=short` | 13 passed, no skips; existing isolated PostgreSQL/Redis, external payment calls mocked |
| `UV_CACHE_DIR=/tmp/martsplaza-uv-cache uv pip check --python .venv/bin/python` | 81 installed packages compatible |
| Frontend `PATH=/tmp/martsplaza-node/node_modules/.bin:$PATH npm run type-check` | Passed route generation and TypeScript |
| Frontend `npm run lint -- --format json --output-file /tmp/martsplaza-lint.json` | Failed as expected: 18 errors, 4 warnings; classified in findings register |
| Frontend `PATH=/tmp/martsplaza-node/node_modules/.bin:$PATH npm run lint:baseline` | Passed after formatting new checker; existing 22 findings remain visible |
| Negative lint experiment: temporarily create `scripts/f01-negative-probe.mjs` containing `const = ;`, run `npm run lint:baseline`, assert nonzero and new file's diagnostic key, remove probe in `finally` | Passed: new syntax error rejected; probe removed |
| Python `yaml.safe_load` both workflows with assertions for read-only default, build requiring verify, no credential artifact job, checkout credential persistence disabled | Passed structural review; not a GitHub Actions execution or full actionlint validation |
| `git diff --check -- .github/workflows/build.yaml .dockerignore` in both repos; frontend also `package.json` | Passed touched tracked files |
| `.venv/bin/python scripts/update_implementation_tracker.py --check` | Passed; dependency DAG and evidence references valid |

The first database test invocation inside the network-restricted command sandbox
failed to connect; repeating with permitted network access passed all 13. A first
lint-checker run rejected its own new formatting error, which was corrected
without adding an allowance. `python -m pip check` was unavailable in this uv-managed
venv; the equivalent `uv pip check` above passed with a workspace-safe cache.

## Limits and next work

No fresh network vulnerability audit, Docker build, new empty-database migration,
live provider transaction, full frontend test suite, GitHub workflow run, push or
deployment occurred in F-01. Historical build/migration/audit claims remain dated
in the prior report. Existing legacy suite and security gaps remain tracked;
passing local baseline checks does not validate the redesigned product.

Next ready slices are F-02 (configuration/adapters) and F-06 (test/security
foundation). Prior artifact exposure needs investigation by the deployment owner;
removing the workflow cannot revoke existing secrets or historical artifacts.

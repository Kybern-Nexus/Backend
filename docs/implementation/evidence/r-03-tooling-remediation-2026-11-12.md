# R-03 development-tool advisory remediation — 2026-11-12

E-R03-002 closes R03-S05 from the initial engineering baseline. The full npm
audit previously reported 25 affected development-tool package entries across
three underlying advisories. Production package versions and integrity hashes
are unchanged in this slice.

No repository tests use the Jest API; the actual tests import `node:test`.
The old runner was configured to succeed when it found no tests. Removed the unused Jest dependency/config and
made `npm test` execute `scripts/*.test.mjs`; CI now requires this command.
Removing that unused tree removes deepmerge/glob findings without deleting tests
or relaxing an audit. The remaining TypeScript ESLint packages were updated from
8.72.0 to 8.72.2, with their compatible dependency updates.

The newest TypeScript ESLint patch still declares minimatch 10, affected by
GHSA-g3hv-75wg-m249. A scoped override selects minimatch 11.0.8 **only for
@typescript-eslint/typescript-estree**. Its reviewed call site uses the named
`minimatch` function with `dot: true` to enforce the project-service default-file
allowlist. A real parser/project-service regression verifies normal and hidden
config files are admitted while unrelated files and nested paths are denied.
No package-wide matcher override, forced auto-fix, advisory suppression or
changed application authorization is involved. Node 24.22.0 satisfies the new
matcher's engine range. Remove/re-review the override once the parent declares
a fixed matcher, retaining the regression and full tool checks.

Validation on Node 24.22.0/npm 11.19.1:

- Clean `npm ci --ignore-scripts --no-audit --no-fund` passed.
- `npm test`: **13 passed**, zero skipped, after clean installation.
- `npm run lint:baseline`: passed with zero baseline allowances.
- `npm run type-check` and `npm run build`: passed.
- Isolated browser smoke suite: **3 passed in 9.8s**.
- Full `npm audit --package-lock-only --audit-level=low`: **zero known
  vulnerabilities at every reported severity**; no ignored advisories.
- The lock now contains 570 package entries including its root, down from 803;
  all previous production package versions and integrity hashes were retained.
- Workflow verification includes the unit tests; its security job now blocks low
  and moderate advisories as well as high/critical findings and scanner errors.
- Generated `next-env` formatting was restored to its tracked form; no UI changed.

The raw package-only audit and source snapshot are adjacent. Backend runtime
code/dependencies did not change, so the previous E-R03-001 backend regression
remains applicable; it was not rerun for documentation changes.

R-03 remains in progress for candidate-wide privacy/authorization review,
secret/image/history and CI/action hardening, production security controls and
independent assessment. npm also reports the existing ESLint 9.39.5 lifecycle
deprecation; review migration support with Next/TypeScript ESLint before release.
A clean advisory report does not establish ongoing vendor support or security
certification. R-01/DEC-07 and R-02 deployed acceptance gates remain open.

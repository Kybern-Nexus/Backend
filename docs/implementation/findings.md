# Implementation findings register

Updated 2026-10-20. Roles are responsible disciplines; operational owners still
need to be assigned. An item marked addressed has local evidence, not proof of a
GitHub deployment. F-01 evidence: [verification report](evidence/f-01-baseline.md).

| ID | Finding / consequence | State | Responsible role | Work package / next action |
| --- | --- | --- | --- | --- |
| BASE-01 | Backend workflow uploaded `.env` as an artifact. | Addressed locally | Engineering / security | F-01 removes credential-generation, upload and download jobs. Deployment owner must review historical CI artifacts/access and rotate any previously exposed credentials; local edits cannot clean historical runs. |
| BASE-02 | PR build authenticated to Docker registry and requested unnecessary write permissions. | Addressed locally | Engineering / DevOps | F-01 restricts login to pushes, defaults token to contents-read, disables checkout credential persistence, fixes push-only scan/deploy conditions. |
| BASE-03 | Docker contexts did not exclude local credentials consistently. | Addressed locally | Engineering | F-01 excludes `.env` and `.env.*` in both contexts; only explicit example/sample files are allowed. |
| BASE-04 | Frontend has 13 lint errors and 1 warning. | Open, guarded | Frontend engineering | D-01: auth-derived state and navigation; D-02/E-03: product/store forms and table state; P-02: offer modal; E-06: component creation, impure rendering, remaining presentation/navigation warnings. Reduce corresponding exact allowances after fixes. Keep full lint failing until clean. |
| BASE-05 | Historical npm tooling audit: 5 high / 19 moderate findings; ESLint 9 support warning. | Open | Engineering / security | F-06 refresh audits, validate patched dependency graph or document dated mitigations. Do not force incompatible upgrades. No fresh network audit in F-01. |
| BASE-06 | CI lacks enforced action-SHA pins, dependency/image vulnerability gates, secret scanning and security regression coverage. | Open | Security / DevOps | F-06 add reviewed pins and scans with explicit failure policy; retain informational Scout on trusted pushes. No security clearance implied by F-01. |
| BASE-07 | Existing browser auth relied on bearer/localStorage patterns. | Addressed locally (D-01) | Backend / frontend engineering | D-01 implements server-backed access/refresh HTTP-only cookies, CSRF, rotation/revocation and OAuth/guest/realtime/SSR checks. See evidence/d-01-identity.md; independent assessment remains R-03. |
| BASE-08 | Legacy business tests are not the new product acceptance suite; initial frontend coverage was absent. | Open | Engineering / QA | F-06 establish isolated fixtures and critical negative-path coverage; later domain slices add real tests. CI deliberately runs focused `verification`, not obsolete untriaged suites or empty Jest as a coverage gate. |
| BASE-09 | Existing logging includes full request URLs; rotated files are not durable audit or unified telemetry. | Open | Engineering / security | F-05 remove sensitive URL/query exposure and implement agreed telemetry/audit boundaries; validate redaction. |
| BASE-10 | Money/stock/settlement implementation predates agreed transactional marketplace model. | Open, launch blocker | Backend / finance / security | D-02, C-02, T-01–T-05 replace legacy semantics and validate concurrency, exact amounts, reconciliation and item-level holds. Provider custody remains DEC-01. |
| BASE-11 | Historical dependency/build/migration checks are point-in-time; new GitHub jobs not executed here. | Open verification follow-up | DevOps / engineering | F-03/F-06 run clean-runner builds/migrations, inspect actual GitHub runs after publication; confirm branch protection requires verify and decide deployment environments. No deployment executed in F-01. |
| BASE-12 | Existing diffs contain CRLF/trailing whitespace outside F-01 files. | Open | Engineering | F-02 normalize only touched configuration files; do not mix broad formatting with domain changes. F-01 touched-file whitespace checks pass. |

| LOCAL-01 | Local Tempo has five retained restarts since D-01 despite passing short readiness/export checks; small-host sustained telemetry sizing is unproven. | Open capacity follow-up | DevOps / engineering | R-02: bound ingestion/query/compaction buffers and validate sustained resource usage. D-02 final snapshot was healthy; do not infer production capacity. |

Lint categories: 12 state-in-effect errors and one static-component error; the
remaining warning is the anonymous configuration export. D-02 retired local-only
product editor routes and removed their five error/one warning allowances. Exact
file/rule/severity counts live in frontend `scripts/lint-baseline.json`. Counts are a temporary regression guard, not proof
that equal-count changes preserve behavior. Baseline edits require review.

# R-03 workflow supply-chain review — 2026-11-12

Engineering evidence E-R03-008. This is not independent security acceptance.

## Finding and remediation

R03-S12: both workflows referenced upstream actions through mutable tags. The
registry/deploy steps can receive credentials on push, so the action source must
be reviewable at an immutable revision. Twelve distinct upstream action/version
references were resolved through the official repositories' GitHub API; annotated
tags were dereferenced to commits. Both workflows now use full commit SHAs and
retain version comments. This retains the selected versions; it does not certify
their maintenance status or every line of upstream code. The resolution mapping
is retained in the source snapshot.

The security jobs install a hash-locked PyYAML parser and check action references
before dependency audits. The parser lock copies the existing development lock's
PyYAML 6.0.3 hashes and does not change application dependencies. The checker uses
YAML nodes, handles quoted/flow mappings and reusable workflows, rejects invalid
YAML/duplicate keys, and emits line numbers without source values. Local/Docker
actions require an explicit policy extension. Both copies are byte-identical.
Dependabot opens weekly action updates against development, without automerge.

All jobs now have bounded timeouts (10–45 minutes). Existing read-only PR token
permissions, nonpersisted checkout credentials, push-only secret-bearing steps,
verify/security publication dependencies, and push-only image/provenance/SBOM
publication remain intact. An obsolete commented mutable-action example was
removed from the backend workflow. Frontend maintenance instructions explain
review, local validation and the remaining deployment boundaries.

## Provider payload review

Existing Gemini, SMTP and Web Push adapter checks were rerun with synthetic data.
Gemini tests verify one bounded structured call, API key absent from the URL,
rejected provider/tool output and generic failures without raw provider detail.
SMTP tests verify TLS certificate validation, stable delivery identity and no raw
SMTP exception logging. Web Push tests use real encryption and inspect decrypted
outbound content: only `{"type":"update"}` is sent, regardless of private title
or price arguments; redirects are rejected. These are controlled transports,
not real provider acceptance or a review of every financial/storage payload.
No provider adapter code changed.

## Validation

- Focused checks: 46 passed, 9 database-dependent push cases deselected in 2.54s.
  Includes 15 new workflow checks plus existing model/SMTP/push transport checks.
- Frontend permission/publication assertions also passed against its actual YAML;
  the checker copies match. Both workflows and Dependabot files parse as YAML.
- Original backend workflow fails the immutable-reference checker as expected;
  final workflows pass. Quoted/flow references, duplicate keys and invalid YAML
  mutation cases are covered by regression tests.
- actionlint 1.7.12 passed both workflows; shellcheck/pyflakes subprocess checks
  were disabled. Official release archive SHA-256 was verified before use:
  `8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8`.
- Fresh isolated virtual environment installs requirements-ci.txt with
  `--require-hashes` and successfully validates both workflows.
- Changed Python Ruff/format, frontend documentation Prettier, whitespace and
  tracker/coverage checks pass. Source hashes accompany this report.

This slice changes CI/tooling/docs only. Application full backend regression and
frontend production/browser validation were not repeated; their unchanged source
baselines remain E-R03-006/E-R03-007. Local workflow validation does not prove a
GitHub-hosted build, publication or deployment succeeded.

## Remaining controls

Action commits do not pin transitive tool downloads, runner images or Docker base
images. Branch/environment protection must be verified in repository settings;
a repository checker cannot stop someone authorized to change the checker itself.
Secret/history scanning, blocking image vulnerability policy, lifecycle review,
deployed CDN/collector, other provider payloads, live credentials and independent
assessment remain open. Existing image quickview and Sonar do not establish those
gates. R-03 remains in progress under R-01/DEC-07.

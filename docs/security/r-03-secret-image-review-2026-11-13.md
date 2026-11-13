# R-03 secret history and image controls — 13 November 2026

Engineering evidence E-R03-009. Controls tests passed; release-candidate image
acceptance, external credential cleanup and independent assessment remain open.

## Credential findings and authorized cleanup

R03-S13: the initial backend complete-history scan reported 47 generic-rule
findings. A private review established 43 false positives: 39 source SHA-256
digests, three HTTP response header constants, and one synthetic observability
canary. Only their exact fingerprints were excluded. Four remaining historical
findings contained three distinct obsolete values: ngrok and Redis credentials.
The frontend initially reported zero findings. No values or raw matches are
included in committed reports, logs or artifacts.

The product owner explicitly requested removal everywhere. git-filter-repo
2.47.0 was installed through a PyPI SHA-256-locked wheel. An isolated mirror was
scrubbed, all writable refs reviewed, and an atomic exact-force-with-lease push
updated all 13 branch heads. No tags existed. All heads were verified afterward.
The development tip tree stayed identical (cf75d33 became 26a9429); four legacy
branch tip trees changed. The cloud checkout and its existing stash were also
sanitized. Stored object checks covered 5,768 mirror objects and 5,798 workspace
objects, with zero obsolete-value matches. Both final complete-history scans
reported zero unresolved findings. Temporary plaintext replacement rules were
deleted. The exact false-positive fingerprints were translated to sanitized
commit IDs; no credential was suppressed.

See `credential-removal-2026-11-13.md`, its audit JSON, sanitized revision map
and GitHub Support handoff. 41 read-only pull refs were affected at preparation;
retained GitHub views/objects and other people's clones cannot be erased here.
Revocation remains unconfirmed. Engineering clones must resynchronize without
merging old history. History removal is not credential invalidation.

## Enforced scanner boundaries

The complete-history CI job is a required predecessor of build publication. It
rejects shallow clones and uses explicit Gitleaks defaults, with inline allow
comments disabled. Every run proves clean, leaking and removed-from-tip-history
controls using a random, never-issued token. Source credentials/provider calls
are never used in this canary.

R03-S14: informational image quickview is replaced by a failing deployment gate.
PRs scan their locally loaded image; pushes scan the exact published digest.
HIGH/CRITICAL/UNKNOWN findings, including unfixed ones, and end-of-life OS reports
block deployment. LOW/MEDIUM counts remain visible. Empty/invalid results,
scanner errors, checksum mismatches and inherited scan bypasses cannot clear a
run. The current registry/attestation flow is retained: scanning follows push,
so this does not establish a pre-publication vulnerability gate. External CD
must honor checks independently.

Gitleaks 8.30.1 and Trivy 0.76.2 archive/binary SHA-256 values are locked in both
repositories. Official release checksums were verified before execution. The
stdlib installer supports Linux amd64. Both scanner implementations and locks
are byte-identical. Raw matches, image configuration and logs exist only in
private temporary directories and are deleted; only explicit summary fields
are emitted/uploaded. CLI errors have fixed messages. See
`secret-image-controls.md` for commands, policy and maintenance.

## Validation and limits

- Focused Python CI/scanner checks: 44 passed in 0.21s. Includes malformed reports,
  unknown/unfixed/end-of-life outcomes, private field canaries, unavailable or
  inconsistent scanners, shallow history, bypass options and both installer hashes.
- Actual pinned Gitleaks canary: clean passes, fake issued-format token blocks,
  deleting it from the tip still blocks; token absent from all printed summaries.
- Backend and frontend complete reachable histories: zero unresolved findings
  after cleanup/exact non-secret fingerprint review. Staged new files are also
  checked before publication; final committed histories are rescanned.
- Five frontend YAML permission/gating assertions passed against its actual
  workflow; scanner copies match. Both workflows parse and pass checksum-verified
  actionlint 1.7.12 (shellcheck/pyflakes integrations disabled). Immutable action
  checks, changed Python Ruff/format, docs Prettier, whitespace and tracker checks pass.
- Actual Trivy scan of existing `martsplaza-backend:dev`: blocked as expected:
  HIGH 150, CRITICAL 8, UNKNOWN 59, MEDIUM 167, LOW 125; OS not end-of-life.
  This cached image has no source revision label and was not rebuilt as the
  candidate. Its report validates the negative gate, not current-candidate
  vulnerability status. No final candidate image is approved by this evidence.

Application source/schema/dependency versions did not change in this slice;
current development tip files remained identical through the history cleanup.
Full application/browser suites were not repeated for CI/tooling changes. Prior
source-hash-based evidence remains historical; the rewrite map preserves revision
lookup. Local checks do not prove GitHub-hosted deployment or live-provider
acceptance. Candidate image rebuild/remediation, runtime/lifecycle/remaining
provider review, GitHub retained copies, credential revocation, repository
protections and independent assessment remain open under R-01/DEC-07.

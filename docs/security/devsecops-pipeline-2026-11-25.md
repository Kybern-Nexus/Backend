# Development deployment gates (review issue 7)

The EC2 backend and Cloudflare frontend workflows now contain their own required
verification jobs. The removed Render workflows are not restored. This avoids an
independent deployment workflow racing ahead of a separate, failed CI run.

## What runs

| Boundary | Backend | Frontend |
| --- | --- | --- |
| Static analysis | Ruff Bandit-derived `S` rules on runtime source | Next/React ESLint plus no-eval, no-implied-eval, no-new-func and no-script-url |
| Tests | Isolated PostgreSQL, Redis, RabbitMQ, Elasticsearch and Mailpit; migrations then full verification with broker tests | Node tests, clean lint baseline, types, Next production build and Chromium browser suite |
| Dependencies | Hash-locked runtime/development dependency audit; strict failure policy | Full lockfile audit, including development dependencies, blocks low severity and above |
| Secrets | Checksum-locked Gitleaks, clean/leaking/removed-history canaries and complete reachable history | Same |
| Inventory | CycloneDX dependency SBOM, retained 14 days | Same |
| Deliverable | Local candidate image, non-root/native-library checks, checksum-locked Trivy; high/critical/unknown and end-of-life images block publication | Vinext/Cloudflare build after required checks |
| Deployment | Publish only the scanned image; deploy its repository digest; await scoped Compose service health and migration success | Push-only deployment followed by an HTTP check of the development login page |

Ruff exceptions in `ruff-security.toml` are documented, file/rule scoped reviews
of public token labels, public heartbeat paths, non-cryptographic identifiers,
best-effort cleanup, and literal-only migration DDL. They do not disable security
analysis globally. Test source is separate from runtime source. ESLint excludes
only generated outputs and the existing approved static design reference.
The lint baseline is empty; this does not permit a growing baseline of findings.
These static checks do not replace authorization tests or an independent review.

No premium CodeQL entitlement is assumed for these private repositories. Source
analysis, dependency/secret/container scans and negative-path integration tests
remain required without that entitlement.

## Events, credentials and ownership

Both workflows run on all PRs and development/main pushes. Only development
pushes publish or deploy; main pushes run checks without those credentials. Manual dispatch performs
verification/build checks; it does not publish or deploy. No `pull_request_target`
is used. Checkouts disable persisted credentials. Verification/security jobs have
read-only repository access and no deployment/provider secrets. Publication and
deployment credentials are referenced only behind push conditions.

Backend `build` requires `verify`, `security` and `secret-scan`. The image is
loaded locally with publication disabled, scanned, then pushed on development
pushes only. `deploy` requires that successful build and receives its exact image
digest. It cannot accidentally pull a newer mutable `integration` tag. The last
healthy digest is persisted to the private EC2 env file, without printing its
contents. SSH key material is removed with an exit trap, including failures. The server is
verified against the versioned ED25519 public host key in
`ops/deploy/ec2-host-key.pub`, with strict checking and a fixed host alias. It does
not trust a fresh network-supplied key on each ephemeral runner. The owner supplied
that public key from their trusted EC2 terminal on this date; no SSH private key
is requested or committed.

Frontend `deploy` requires the same three quality/security jobs. Cloudflare
credentials are absent from those jobs. Both pipelines serialize same-ref runs
and do not cancel an in-progress rollout. Neither pipeline deploys production.

Retain the existing repository secrets: backend registry and EC2 credentials,
frontend Cloudflare credentials and Places key. Never add Payluk, Shipbubble,
SMTP, Google or production database credentials to verification jobs. Integration
fixtures use synthetic identities and forbid actual provider execution.

The backend does not automatically undo a database migration after a failed
rollout. Follow the scoped deployment runbook and assess schema compatibility
before rollback. No global Docker prune or unrelated service restart is used.
The post-deployment health checks are bounded smoke checks, not proof of a full
provider-backed financial or physical-delivery lifecycle.

## Current upstream action versions

Verified against official latest stable releases on 25 November 2026; every
`uses` is pinned to the release's full commit SHA, never a moving version tag.

| Action | Release |
| --- | --- |
| actions/checkout | v7.0.1 |
| actions/setup-python | v7.1.0 |
| actions/setup-node | v7.1.0 |
| actions/upload-artifact | v7.0.2 |
| docker/setup-buildx-action | v4.4.1 |
| docker/build-push-action | v7.4.0 |
| docker/login-action | v4.8.0 |

Existing weekly Dependabot action updates remain enabled. Review each proposed
release and compatibility before advancing a pin. `scripts/check_ci_actions.py`
rejects mutable references and malformed YAML; actionlint v1.7.12 also validated
both workflows locally. Pinning actions does not make runner images or package
install scripts immutable.

## Findings addressed while restoring gates

- Updated Vite to 8.3.8 and its vulnerable transitive compression package through
  a pinned fflate override. The complete frontend audit reports zero findings.
- Updated dnspython to 2.9.2 and OpenTelemetry's locked family to 1.45.2, including
  corresponding official transitive versions. The backend audit reports zero
  findings; runtime/development hashes were regenerated and installed.
- Corrected SSR session redirect refusal to match its existing security contract.
- Removed synchronous query-to-draft effects, render-time payment clocks and
  missing refresh dependencies; user drafts and expiry behaviour remain explicit.
- Corrected stale 3% ledger test expectations to the approved 5% policy, preserving
  conservation checks. Compose tests now validate the configured default bind
  rather than assuming every port string is an unconfigurable literal; owner
  host ports were not changed.
- Reviewed 34 historical secret findings: public Payluk OpenAPI example payment
  tokens and two `replace` placeholders. `.gitleaksignore` contains only the exact
  reviewed commit/file/line fingerprints, not path or rule-wide exclusions. Both
  complete-history scans and the leaking-history canary pass. No actual credential
  was printed, added to Git, or declared revoked by this review.
- The OAuth linking policy conflict exposed by verification is addressed separately
  under the owner's explicit password-confirmation decision; see the linking guide.

## Acceptance record

See `docs/implementation/evidence/devsecops-and-google-linking-2026-11-25.md` for
exact verification results, successful development rollouts and remaining launch work. Do not infer a green
hosted workflow merely from valid YAML or locally passing tests. Repository branch
protection and required reviewers are organization settings; source workflows do
not attest those settings are enabled. Require the named quality/security jobs on
PRs as part of repository governance.

## 3 December 2026: shorter verification and fresh OS patches

Backend verification now uses four independent service-backed shards followed by
one stable `verify` gate. Every test file is assigned once; publication waits for
all shards and the existing security/secret gates. Local verification remains
unsharded unless `--shard-index` and `--shard-count` are supplied. Slow-test timings
are printed; recovery artifact names include the shard number.

The Docker `base` stage deliberately bypasses layer caching so `apk upgrade`
fetches current security fixes each build. The `SECURITY_PATCH_REVISION` argument
is also set to the CI run ID and attempt: this changes dependent cache keys and
prevents a refreshed base command from being combined with an old runtime layer.
Manual release builds must also supply a fresh value or disable all layer cache;
the `local` default preserves existing development Compose commands.
A cached upgrade instruction is not continuing security maintenance. Container
scan failures now include public package/fix coordinates without exposing raw
scanner data. See [repair evidence](../implementation/evidence/r-03-ci-runtime-2026-12-03.md).

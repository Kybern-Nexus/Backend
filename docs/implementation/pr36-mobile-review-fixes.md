# PR36 mobile integration and merchant-default review fixes

Date: 2026-12-12. PR branch: feat/mobile-auth. Reviewed commits: 04d1940 and d4e0c3c. Changes apply to the PR only; this document does not assert an EC2 deployment or native release.

## Implemented

- Native registration, resend, verification, forgot-password and reset-password use the mounted identity recovery services and one-use SecurityAction tokens. Typed request validation replaces missing/legacy schema imports.
- Login preserves password whitespace. Native recovery accepts the current client's one-password reset payload while enforcing backend strength rules and optional confirmation.
- Shared cart/session/conversation ownership recognizes native credentials. Shared mutation CSRF checks authenticate cookie-less native Bearer requests before exemption. Browser and mixed-transport requests retain CSRF protection.
- Refresh throttling scopes the identity bucket to the presented credential and retains an IP budget. Missing identities are bounded by peer rather than one global empty account key.
- Shared security actions can use native password-authenticated sessions. Role changes return replacement native tokens; password/security changes revoke browser and native sessions.
- A PostgreSQL trigger also revokes native sessions after direct SQL account security changes. Migration m02a20261212 invalidates pre-existing native credentials once; testers must sign in again after deployment.
- Merchant defaults remain disabled/unconfirmed. No state/city, physical pickup confirmation, product category, parcel weight or box size is silently invented. Revision-zero seeded drafts require an explicit merchant save before fulfilment/packing use.
- CI builds/scans candidates alongside verification, with publication gated on every required check. Eight isolated duration-weighted test shards replace four alphabetical shards. See [CI performance and publication gates](../operations/ci-performance.md). Repeated static/tracker/restore checks run once; dependency cache keys reference the lock files explicitly. The existing immutable action references remain pinned.

## Local verification

The following use isolated backend_verify PostgreSQL and Redis, synthetic users and blocked provider operations:

- Native auth plus browser/session/guest-conversation regressions: 60 passed.
- Final CI security/sharding/migration-head checks: 57 passed.
- Final shipping-packing/defaults/fulfilment/guest-cart/native regression run: 56 passed in 98.15 seconds (native tests overlap the earlier run). Across these three groups, 159 distinct selected checks passed.
- Fresh isolated PostgreSQL upgrade through m02a20261212 passed. Backup/restore rehearsal verified matching schema and snapshot across 182 tables in 1.924 seconds, with its temporary database removed. This is synthetic recovery evidence, not production recovery proof.
- Local Docker build installed the locked dependencies and assembled most runtime layers, then exceeded this cloud workspace's 8 GB disk. No successful local image-build claim is made; the hosted candidate build and mandatory image scan remain the acceptance gate.
- Final Ruff security analysis, immutable-action validation, tracker validation and whitespace checks passed.

See docs/api/mobile-auth.md for the contract and required native client token handling. No manual provider transaction or live financial operation was run for these fixes.

## Remaining acceptance

- Hosted CI must validate this PR head and measure actual cold/warm duration. Five minutes is a target, not a guaranteed maximum: runner queueing, image pulls and vulnerability-database downloads are external dependencies.
- A complete device/provider checkout, deep-link navigation and secure token-storage acceptance belong to the native release. The current mobile client must retain credentials on transient refresh/network errors rather than clearing them indiscriminately.
- Deploy the merged version and reconfirm any merchant settings created as revision-zero inferred defaults. Existing confirmed settings remain intact.

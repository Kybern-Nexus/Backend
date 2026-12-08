# Database/browser polling optimization

Implemented locally on 8 December 2026; not deployed or measured on EC2/Neon.

- 32 backend tests passed: bounded idle/error backoff and recovery, interactive lane ceiling, real PostgreSQL lane separation, concurrent publication, durable deadlines, replay/idempotency and clean shutdown.
- 44 frontend unit/runtime tests passed, including cache observer reuse, mutation invalidation, outage interval recovery, session and Cloudflare runtime tests.
- TypeScript passed after regenerating stale generated Next route types. Frontend lint baseline, backend security lint and tracker validation passed. A production frontend build was not run; deployment timing remains unverified.
- Local verification database had an old admin identity table despite a current revision marker. Applied the existing identity preparation migration to loopback `backend_verify` only; no application migration added. Fairness tests now import the existing retained-work isolation fixture, so unrelated synthetic pending rows cannot affect their assertions.
- Cloudflare runtime test requires its dev registry in an allowed writable path; used `CLOUDFLARE_DEV_REGISTRY_PATH=/tmp/marts-polling-cf-registry`. Initial sandbox/config failures were resolved, not skipped.
- Owner's frontend payout quote layout commit 196a0de was reviewed and preserved.
- Existing payout recovery evidence/tracker edits were retained.

See [the audit and deployment checks](../../operations/database-activity.md). Automated tests do not establish deployed browser timings, provider financial lifecycle or lower Neon charges. No database credentials, provider secrets or history rewrites are part of this change.

## CI secret-scan follow-up

Gitleaks v8.30.1 reported one `generic-api-key` finding in commit a535496, at source-manifest line 32. The value is a SHA-256 digest for `Frontend/context/authContext.tsx`; recomputing that file's digest confirmed an exact match. Added only the finding's exact commit/file/rule/line fingerprint to `.gitleaksignore`, consistent with the repository's existing reviewed-digest policy. No credential was committed or rotated for this finding; no path/rule exclusion or Git history rewrite was introduced.

The same pinned full-history CI wrapper now reports zero findings. The real scanner canary still detects an issued-format synthetic token both before and after its removal from the branch tip.

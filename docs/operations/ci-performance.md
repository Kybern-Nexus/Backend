# Backend CI performance and publication gates

The goal is required checks within five minutes on warm GitHub-hosted runners.
This is a target, not a measured guarantee: runner queues, cold image pulls,
security-feed availability and deployment health waits remain variable. A new
hosted run must establish the result after this change.

## Measured baseline

[Run 78](https://github.com/Kybern-Nexus/Backend/actions/runs/48945875246), commit
`04d1940d2f617e96d84620fff445f5a5250907e3`, used four isolated verification jobs.
GitHub job logs show pytest durations of 292.27, 258.74, 187.18 and 229.28 seconds
for shards 0–3. Container startup, Python setup, locked dependency installation
and migrations added approximately 90–100 seconds before pytest. The longest
verification job therefore exceeded six minutes before the image build could
start. Shard 0 also exposed a real fulfilment regression; this optimization does
not skip that test or turn its failure into success.

The top twenty phase timings per job identify expensive files, notably shipping
packing (at least 71 seconds), courier pickup (67), courier cancellation (56),
courier collection (49) and durable payout dispatch (31). These are observed
**lower bounds**, not complete file profiles.

## Changes

- Eight independent jobs retain a separate PostgreSQL/Redis/RabbitMQ/Elasticsearch/
  Mailpit service set and all required tests. Whole files remain together.
- `scripts/run_verification.py` deterministically assigns the longest measured
  files first, using documented cost hints and a positive estimate for other
  files. No file is excluded. CI emits all phase durations for recalibration.
- Static analysis, tracker validation and the standalone restore rehearsal run
  once in shard 0, still inside the mandatory verification gate. Database restore
  tests elsewhere in the suite remain unchanged.
- Pip downloads are cached against explicit lock files; every installation still
  verifies hashes. Skipping installation-time bytecode compilation removes work
  repeated across runners. Audit results, OS security updates and image scans are
  never reused as evidence for a later run.
- Candidate image build, non-root/native dependency checks and Trivy scan start
  alongside verification, dependency audit and complete-history secret scanning.
  All existing immutable action pins and OS patch refresh rules remain intact.

More isolated jobs trade runner startup/compute consumption for elapsed time.
Review complete hosted timings before tuning these hints or increasing runners.

## Publish and retry safety

The required `verify` job requires every shard to succeed. The existing `build`
check remains the publication gate and explicitly fails if verification, security,
secret scanning or candidate preparation failed, was cancelled or was skipped.
Only pushes to development can authenticate, publish or deploy; PR/manual runs
still build and scan but cannot publish.

The scanned candidate is exported only after its checks pass. Its artifact name
includes the run ID and creating attempt; the publisher receives that exact name,
archive SHA-256 and Docker image ID through job outputs. It downloads only from
the same run and verifies both identities before registry authentication/push.
The publisher does not rebuild a different candidate. The artifact expires after
one day; an expired artifact requires rerunning candidate preparation, not
bypassing checks. Failed-job retries consume the original creating-attempt name
rather than guessing the publisher's newer attempt number.

The publisher has only `contents: read` and `actions: read` token permissions for
same-run artifact retrieval. No new third-party action or mutable action tag was
introduced. Deployment keeps its existing pinned SSH host key, scanned registry
digest and health wait. Deployment time itself is not guaranteed below five
minutes.

The dependency builder and patched runtime inherit the same pinned Python/Alpine image. The hashed virtual environment can reuse its build cache when the per-run OS patch revision changes; the runtime still refreshes supported-distribution patches on every CI build and the completed image still passes the mandatory vulnerability scan. Dependency lock changes invalidate that cache.

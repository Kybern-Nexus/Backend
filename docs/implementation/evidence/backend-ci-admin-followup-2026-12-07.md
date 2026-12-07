# Backend CI follow-up — 7 December 2026

Failed run: https://github.com/Kybern-Nexus/Backend/actions/runs/47834183758
Commit: 86e95fb. Dependency audit, history secret scan, static security and fresh
migrations passed. Verification shards 0, 2 and 3 failed; build/deploy correctly
remained blocked. The earlier 89-case admin acceptance was targeted local evidence,
not a full-suite pass, and missed these older staff-session fixtures.

| Cause | Repair | Verification |
| --- | --- | --- |
| Ordinary marketplace cookies expected staff authorization instead of separate staff authentication | Assert 401 without native staff credentials; use native admin cookies for the assigned-staff test | Existing non-disclosure, assignment, MFA expiry and bank-privacy assertions retained |
| Settlement review used marketplace User/BrowserSession fixtures | Use AdminUser/AdminSession and explicit marketplace identity links for participant conflicts | Real assigned/MFA reconciliation; no financial hold removal or money movement |
| Unknown admin ID could appear conflict-free | Conflict helper fails closed for missing, inactive or deleted admin identities | Existing financial/support conflict coverage |
| Marts history unconditionally queried retired orders table | Inspect the optional legacy table before querying it; keep rejecting legacy purchase claims where records exist | Real absent-table regression plus existing legacy, paid/received, dispute and purchase-history tests |
| Added admin service exceeded the six-GiB development cap by 128 MiB | Reduce Elasticsearch container ceiling from 1408 to 1280 MiB; retain 512 MiB JVM heap, ports and service layout | Existing whole-stack memory-envelope test; resource guide reconciled |

Initial targeted run: 58 tests passed (financial security, settlement cases, Marts
expression, local purchase history, Compose and store availability). Configured
static security analysis and tracker/whitespace checks passed.

A first broad local run encountered retained test outbox records; it was stopped.
The retry uses a newly migrated, empty private schema in backend_verify, dedicated
Redis database 15, the isolated RabbitMQ test vhost and actual worker processes.
No application database reset or financial/provider request is authorized by this
verification. External provider traffic remains blocked by test fixtures.

## Replacement hosted verification

Repair commit: a70421b. Replacement workflow:
https://github.com/Kybern-Nexus/Backend/actions/runs/47840386458

All four isolated verification shards and the required aggregate gate passed:

| Shard | Result | Test time |
| --- | --- | --- |
| 0 | 806 passed | 216.08 s |
| 1 | 694 passed | 415.44 s |
| 2 | 709 passed | 335.92 s |
| 3 | 574 passed, 4 existing skips | 177.19 s |

Total: 2,783 passed, four skipped; no failed tests. Each shard also passed its
actual database-restore rehearsal (`snapshot_matches: true`). Dependency audit,
full-history secret scan, static security, fresh migrations, non-root runtime
inspection and candidate container scan passed. Image publication and EC2 deployment/health checks also completed successfully.
The replacement workflow concluded success. No gate or test was
removed to obtain this result.

The original failed run remains historical failure evidence. These hosted results
cover the database restore and Elasticsearch tests as well as the repaired staff,
Marts, notification worker and memory-envelope checks; a private-schema local run
is not substituted for those fresh isolated-service acceptance results.


## Local broad-run limitations

The redundant shared-workspace broad run was interrupted after complete hosted
acceptance: 2,679 passed, three skipped and four failures had been reported. It is
not recorded as a full local pass. Two failures were in the restore fingerprint
helper, whose public-schema contract is incompatible with the private search_path
used for this workspace run (`public.public...` relation lookup). The other two
were Elasticsearch index-creation `SearchUnavailable` results against the shared
local service. Those same tests passed in fresh isolated hosted services, as did
all four restore rehearsals. Do not weaken assertions or extend those production
helpers merely to accommodate this ad hoc private-schema setup. Use an isolated
whole verification database and healthy dedicated search service for a full local
reproduction. No application data or test assertion was deleted to claim success.

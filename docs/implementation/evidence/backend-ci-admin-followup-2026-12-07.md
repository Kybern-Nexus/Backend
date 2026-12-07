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

Full clean-run result and replacement hosted workflow acceptance are recorded
below when observed; the original failed hosted run is not retroactively passed.

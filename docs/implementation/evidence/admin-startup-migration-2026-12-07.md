# Admin startup and migration repair — 7 December 2026

Reviewed Backend development e03b9b2 and martsplaza-admin main a2cd46d.
This change addresses review findings 1 and 2 only, plus the broken fixture
exposed when test collection was restored. It does not approve the admin app
for operational use.

- Corrected the admin router's PayoutDispatch import to commerce.execution_models.
  Importing main and generating the admin OpenAPI paths now succeeds.
- Added a no-schema-change Alembic merge revision a01m20261207, retaining both
  a01b20261207 (admin) and c01w20261207 (waitlist) as parents. Neither history is
  rewritten. Deployment can continue to use alembic upgrade head.
- Repaired the new finance database-guard test: use a required store address,
  an explicit synthetic database-guard fixture instead of a nonexistent release
  target, a savepoint for the rejected update, and rollback of all fixture data.
  Production financial behavior is unchanged.
- Added regression checks for one migration head and application/admin OpenAPI
  registration.

Validation uses only backend_verify and synthetic identities. Upgrade to head
passed on the isolated database; API import/OpenAPI and static security analysis
passed. All 31 focused admin, migration/startup, browser-session, waitlist and
support-access/work tests passed. Full verification collection succeeded with
2,774 tests; collection is not a full-suite execution. Tracker validation and
whitespace checks passed. No EC2 migration or provider operation was run from
this workspace.

## Remaining review findings

3. Real backend staff login is represented as the seeded Super Admin in the UI.
4. Local demo authentication, browser-persisted state and synthetic data/actions
   remain mixed with operational screens and API failure states.
5. Finance-case hold resolution lacks verified provider resolution evidence and
   buyer-conflict exclusion.
6. Admin ledger/analytics/order queries reference nonexistent ORM attributes.
7. The admin dispute queue grants global results to assignment-scoped cases.read.
8. Admin sign-out does not revoke the backend browser session.
9. Product restore omits the backend-required client_id.
10. Release/payout recovery ignores operator reason/idempotency input and lacks
    its own immutable operator audit.

These remain planned fixes. Preserve server permission checks and do not mistake
the passing startup checks for acceptance of these privileged workflows.

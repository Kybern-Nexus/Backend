# CI migration rehearsal isolation — 2026-12-08

## Reported failure and cause

The owner supplied CI shard index 1/4 output: 854 passed and two legacy purchase
history checks failed with `UndefinedTable: orders`. The legacy assertions are
correct: a delivered/successful legacy JSON order must not be counted as verified
modern purchase completion.

The upgrade rehearsal introduced in the preceding release-review work used a
new schema with `search_path=<temporary schema>,public`. During a fresh historical
migration sequence, `DROP TABLE orders IF EXISTS` could resolve the *shared*
public table before that rehearsal created its own version. The older identity
upgrade test used the same unsafe fallback. A module-only run could pass while
a sharded run lost the table earlier in its test order. This was a migration-test
isolation defect, not evidence that a production table or payment was missing.

## Correction

Both upgrade rehearsals now use `verification/migration_isolation.py` to create
separate disposable PostgreSQL databases. Each has its own public schema and
extensions, so pg_trgm operator classes remain available without granting the
historical migration access to the parent database's relations. The helper
requires the loopback `backend_verify` source, generates its own unique database
name, and removes only that temporary database on exit. CI's isolated database
role needs database-creation privileges; the application runtime gains none.

The tests additionally compare source current/public table names and PostgreSQL
object IDs before/after the rehearsal, detecting both deletion and replacement.
Identity migration assertions and the exact upstream-branch-to-head check remain.
The purchase-history tests and their assertions are unchanged. No production
code, schema migration, provider configuration or CI skip was introduced.

## Verification

With isolated test settings and a migrated parent schema:

```sh
MARTSPLAZA_INTEGRATION_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_admin_finance.py verification/test_admin_identity_migration.py verification/test_local_purchase_history.py --tb=short
```

14 passed in 28.17 seconds, including both reported failing cases, both migration
rehearsals and the shared-table preservation checks. The local parent connection
used PGOPTIONS to select a private migrated verification schema; each child
rehearsal used its own database, with no parent fallback. Configured Ruff security,
modified-source F821 and diff checks passed. The full broker shard was not rerun
locally; the next push's CI run supplies that separate acceptance result.

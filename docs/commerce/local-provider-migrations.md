# Updating a local database before provider testing

Payluk and shipping migrations share the application's Alembic history. You do
not need to run each revision manually, delete your database or create a new
account because you skipped earlier updates. Keep your existing database volume
and back it up before applying migrations if it contains data you need.

After pulling a validated development update, from the Backend directory:

```sh
docker compose --env-file .env.compose -f compose.dev.yaml --profile app build migrate api worker dispatcher
docker compose --env-file .env.compose -f compose.dev.yaml up -d postgres
docker compose --env-file .env.compose -f compose.dev.yaml --profile app run --rm migrate
docker compose --env-file .env.compose -f compose.dev.yaml --profile app up -d api worker dispatcher
docker compose --env-file .env.compose -f compose.dev.yaml exec -T api venv/bin/python -m alembic current
docker compose --env-file .env.compose -f compose.dev.yaml exec -T api venv/bin/python -m alembic heads
```

Proceed to application testing only if the migration command exits successfully
and `current` matches `heads`. A migration failure needs investigation; do not
use `alembic stamp head` to bypass it or remove the database volume. The commands
use your configured ports and do not change them. Rebuilding ensures Alembic
and all application processes use the same pulled migration files.

Credentials remain in ignored local environment files. Schema upgrades do not
enable a provider, approve financial capabilities, or convert test records into
live records. Keep test credentials while validating the normal application
flows. See the [integration standard](../implementation/provider-integration-standard.md).

"""Local synthetic DB restore rehearsal; never starts workers or provider adapters."""

import hashlib
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from sqlalchemy import create_engine, text


class RestoreError(RuntimeError):
    pass


def require_source(engine, container):
    url = engine.url
    if url.database != "backend_verify" or url.host not in {
        "127.0.0.1",
        "localhost",
        "::1",
    }:
        raise RestoreError("Only the loopback backend_verify database is allowed")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,100}", container):
        raise RestoreError("Invalid PostgreSQL container name")
    if not url.username or not url.password:
        raise RestoreError("Explicit isolated database credentials are required")


def command(engine, container, program, *arguments, stdin=None, stdout=None):
    environment = {
        **os.environ,
        "PGUSER": engine.url.username,
        "PGPASSWORD": engine.url.password,
    }
    # Values are inherited by Docker from the environment, never placed in argv.
    argv = [
        "docker",
        "exec",
        "-i",
        "-e",
        "PGUSER",
        "-e",
        "PGPASSWORD",
        container,
        program,
        "--host=127.0.0.1",
        "--port=5432",
        *arguments,
    ]
    try:
        result = subprocess.run(  # noqa: S603 -- fixed programs/arguments; validated container, no shell
            argv,
            stdin=stdin,
            stdout=stdout or subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=environment,
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RestoreError("PostgreSQL rehearsal command could not complete") from None
    if result.returncode:
        # stderr can contain SQL values; export only a fixed failure category.
        raise RestoreError("PostgreSQL rehearsal command failed")
    return result.stdout


def fingerprint(connection):
    """Hash every public table row and schema object without exporting row contents."""
    quote = connection.dialect.identifier_preparer.quote
    tables = list(
        connection.scalars(
            text(
                "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
            )
        )
    )
    result = {}
    for table in tables:
        hashed, count = hashlib.sha256(), 0
        rows = connection.execution_options(stream_results=True).execute(
            text(
                f"SELECT to_jsonb(t)::text FROM public.{quote(table)} t ORDER BY to_jsonb(t)::text"  # noqa: S608 -- catalog name quoted by SQLAlchemy
            )
        )
        for value in rows.scalars():
            encoded = value.encode()
            hashed.update(len(encoded).to_bytes(8, "big"))
            hashed.update(encoded)
            count += 1
        result[table] = {"rows": count, "sha256": hashed.hexdigest()}
    connection.execution_options(stream_results=False)

    def expression(table, value):
        # PostgreSQL folds equivalent casts/array literals when dump SQL is reparsed.
        # Compare the planner-normalized projection, never execute the expression.
        plan = connection.scalar(
            text(
                f"EXPLAIN (VERBOSE, FORMAT JSON, COSTS OFF) SELECT ({value}) AS restore_expression FROM public.{quote(table)} AS restore_probe"  # noqa: S608 -- expression from trusted catalog, EXPLAIN only
            )
        )
        return plan[0]["Plan"]["Output"]

    columns = list(
        connection.execute(
            text(
                "SELECT table_name,column_name,row_number() OVER(PARTITION BY table_name ORDER BY ordinal_position),data_type,udt_name,is_nullable,column_default,collation_name FROM information_schema.columns WHERE table_schema='public' ORDER BY table_name,ordinal_position"
            )
        )
    )
    constraints = []
    for row in connection.execute(
        text(
            "SELECT c.conname,c.conrelid::regclass::text,c.contype,c.convalidated,c.condeferrable,c.condeferred,pg_get_constraintdef(c.oid),pg_get_expr(c.conbin,c.conrelid) FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace WHERE n.nspname='public' ORDER BY 1,2,7"
        )
    ).all():
        definition = expression(row[1], row[7]) if row[2] == "c" else row[6]
        constraints.append((*row[:6], definition))
    indexes = []
    query = """SELECT t.relname,i.relname,a.amname,x.indisunique,x.indisprimary,x.indisexclusion,
      x.indisvalid,x.indisready,x.indnullsnotdistinct,x.indnkeyatts,x.indnatts,x.indoption::text,
      ARRAY(SELECT pg_get_indexdef(i.oid,k,true) FROM generate_series(1,x.indnatts) AS k),
      pg_get_expr(x.indpred,x.indrelid),i.reloptions
      FROM pg_index x JOIN pg_class i ON i.oid=x.indexrelid JOIN pg_class t ON t.oid=x.indrelid
      JOIN pg_namespace n ON n.oid=t.relnamespace JOIN pg_am a ON a.oid=i.relam
      WHERE n.nspname='public' ORDER BY t.relname,i.relname"""
    for row in connection.execute(text(query)).all():
        predicate = expression(row[0], row[13]) if row[13] else None
        indexes.append((*row[:13], predicate, row[14]))
    queries = [
        "SELECT t.tgname,pg_get_triggerdef(t.oid) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND NOT t.tgisinternal ORDER BY 1,2",
        "SELECT p.proname,pg_get_function_identity_arguments(p.oid),pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' AND p.prokind IN ('f','p') ORDER BY 1,2,3",
        "SELECT sequencename,start_value,min_value,max_value,increment_by,cycle,cache_size,last_value FROM pg_sequences WHERE schemaname='public' ORDER BY sequencename",
    ]
    objects = [columns, constraints, indexes] + [
        connection.execute(text(query)).all() for query in queries
    ]
    schema = hashlib.sha256()
    sections = {}
    for name, rows in zip(
        ["columns", "constraints", "indexes", "triggers", "functions", "sequences"],
        objects,
        strict=True,
    ):
        section = hashlib.sha256()
        for row in rows:
            section.update(repr(tuple(row)).encode())
            section.update(b"\0")
        sections[name] = section.hexdigest()
        schema.update(section.digest())
    return {
        "tables": result,
        "schema_sha256": schema.hexdigest(),
        "schema_sections": sections,
    }


@contextmanager
def restored_database(engine, *, container=None):
    """Yield an exact temporary restore for local checks; always remove our target."""
    container = container or os.environ.get(
        "TEST_POSTGRES_CONTAINER", "backend-postgres"
    )
    require_source(engine, container)
    started = perf_counter()
    database = "martsplaza_restore_" + uuid4().hex
    admin = create_engine(
        engine.url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    restored = None
    created = False
    report = {
        "scope": "isolated_synthetic_rehearsal",
        "application_workers_started": False,
        "production_recovery_verified": False,
        "source_database": "backend_verify",
    }
    try:
        with tempfile.TemporaryDirectory(prefix="martsplaza-restore-") as directory:
            archive = Path(directory) / "snapshot.dump"
            # Confirm Docker reaches the exact same local server before using pg_dump.
            with engine.connect() as identity:
                expected = str(
                    identity.scalar(
                        text("SELECT system_identifier FROM pg_control_system()")
                    )
                ).strip()
            observed = (
                command(
                    engine,
                    container,
                    "psql",
                    "--dbname=backend_verify",
                    "--tuples-only",
                    "--no-align",
                    "--command=SELECT system_identifier FROM pg_control_system()",
                    "--no-psqlrc",
                )
                .decode()
                .strip()
            )
            if observed != expected:
                raise RestoreError(
                    "The PostgreSQL container does not match the isolated source server"
                )
            with engine.connect().execution_options(
                isolation_level="REPEATABLE READ"
            ) as source:
                with source.begin():
                    snapshot = source.scalar(text("SELECT pg_export_snapshot()"))
                    before = fingerprint(source)
                    descriptor = os.open(
                        archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
                    )
                    dump_started = perf_counter()
                    with os.fdopen(descriptor, "wb") as output:
                        command(
                            engine,
                            container,
                            "pg_dump",
                            "--dbname=backend_verify",
                            "--format=custom",
                            "--no-owner",
                            "--no-privileges",
                            "--snapshot=" + snapshot,
                            stdout=output,
                        )
                    report["backup_seconds"] = round(perf_counter() - dump_started, 3)
            report["backup_bytes"] = archive.stat().st_size
            with admin.connect() as connection:
                connection.execute(text('CREATE DATABASE "' + database + '"'))
            created = True
            restore_started = perf_counter()
            with archive.open("rb") as input_file:
                command(
                    engine,
                    container,
                    "pg_restore",
                    "--dbname=" + database,
                    "--single-transaction",
                    "--exit-on-error",
                    "--no-owner",
                    "--no-privileges",
                    stdin=input_file,
                )
            report["restore_seconds"] = round(perf_counter() - restore_started, 3)
            restored = create_engine(
                engine.url.set(database=database), pool_pre_ping=True
            )
            with restored.connect() as connection:
                after = fingerprint(connection)
            if before != after:
                changed_tables = [
                    name
                    for name in before["tables"]
                    if before["tables"][name] != after["tables"].get(name)
                ]
                changed_sections = [
                    name
                    for name in before["schema_sections"]
                    if before["schema_sections"][name]
                    != after["schema_sections"].get(name)
                ]
                raise RestoreError(
                    "Restored snapshot differs: "
                    + str(
                        {"tables": changed_tables, "schema_sections": changed_sections}
                    )
                )
            report.update(
                {
                    "snapshot_matches": True,
                    "tables_verified": len(before["tables"]),
                    "rows_verified": sum(t["rows"] for t in before["tables"].values()),
                    "schema_matches": True,
                }
            )
            yield restored, report
    finally:
        if restored:
            restored.dispose()
        try:
            if created:
                with admin.connect() as connection:
                    # Generated name only; never drop a caller-supplied database.
                    connection.execute(
                        text('DROP DATABASE "' + database + '" WITH (FORCE)')
                    )
                report["temporary_database_removed"] = True
        finally:
            admin.dispose()
            report["total_seconds"] = round(perf_counter() - started, 3)

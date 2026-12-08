"""Whole-database isolation for historical migrations and extension objects."""

import os
from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import create_engine, text


def parent_relations(connection):
    """Detect dropped/recreated shared tables as well as missing ones."""
    return set(
        connection.execute(
            text("""SELECT n.nspname,c.relname,c.oid FROM pg_class c
      JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname IN (current_schema(),'public') AND c.relkind IN ('r','p')""")
        )
    )


@contextmanager
def migration_database(source):
    if source.url.database != "backend_verify" or source.url.host not in {
        "127.0.0.1",
        "localhost",
        "::1",
    }:
        raise RuntimeError(
            "Migration rehearsal requires the isolated loopback verification database"
        )
    name = "martsplaza_migration_" + uuid4().hex
    with source.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        db.execute(text('CREATE DATABASE "' + name + '" TEMPLATE template0'))
    destination = create_engine(
        source.url.set(database=name), connect_args={"options": "-c search_path=public"}
    )
    try:
        # Public is now private to this disposable database. Extensions such as
        # pg_trgm remain visible without exposing the source database's tables.
        env = dict(os.environ, DB_NAME=name, PGOPTIONS="-c search_path=public")
        yield destination, env
    finally:
        destination.dispose()
        with source.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
            db.execute(text('DROP DATABASE "' + name + '" WITH (FORCE)'))

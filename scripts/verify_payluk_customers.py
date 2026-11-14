"""Onboard synthetic staging fixtures with a durable, one-POST submission fence.

This private SQLite journal is lab evidence, not application identity storage.
Only example.invalid profiles are generated; no BVN or real bank data is sent.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.infrastructure.payluk import StagingConfig
from api.infrastructure.payluk_customers import (
    CustomerIdentity, CustomerProfile, PaylukUnavailable, StagingCustomers,
)


def verify_fixtures(db, client, *, create=False):
    results = []
    for role in ("buyer", "seller"):
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT email, state, customer_id, phone FROM fixtures WHERE role=?", (role,)
            ).fetchone()
            if row is None:
                if not create:
                    results.append({"role": role, "state": "not_created"})
                    continue
                namespace = getattr(client, "fixture_namespace", "unit-fixtures")
                email = "martsplaza-staging-" + namespace[:16] + "-" + role + "@example.invalid"
                suffix = int(hashlib.sha256((namespace + role).encode()).hexdigest(), 16) % 1000000
                phone = f"0800{suffix:06d}{0 if role == 'buyer' else 1}"
                db.execute(
                    "INSERT INTO fixtures(role,email,state,customer_id,phone) VALUES (?,?,?,NULL,?)", (role, email, "new", phone)
                )
                row = (email, "new", None, phone)
        profile = CustomerProfile("MartsPlaza", "Staging" + role.title(), row[0], row[3])
        try:
            identity = client.lookup(profile)
            if identity is None and row[1] == "new" and create:
                # Persist before POST. Other processes and all subsequent runs
                # are lookup-only, even if this process dies before dispatch.
                with db:
                    claim = db.execute(
                        "UPDATE fixtures SET state='submitting' WHERE role=? AND state='new'",
                        (role,),
                    ).rowcount
                if claim:
                    identity = client.create_once(profile)
            if identity is None:
                raise PaylukUnavailable()
            if row[2] is not None and identity.customer_id != row[2]:
                raise PaylukUnavailable()
            observed = client.verify(identity, profile)
            if not observed.active or not (observed.can_buy if role == "buyer" else observed.can_sell):
                raise PaylukUnavailable()
            with db:
                existing = db.execute(
                    "SELECT customer_id FROM fixtures WHERE role=?", (role,)
                ).fetchone()[0]
                if existing is not None and existing != observed.customer_id:
                    raise PaylukUnavailable()
                db.execute(
                    "UPDATE fixtures SET state='verified',customer_id=? WHERE role=?",
                    (observed.customer_id, role),
                )
            results.append({"role": role, "state": "verified"})
        except PaylukUnavailable:
            results.append({"role": role, "state": "reconciliation_required"})
    return {"environment": "staging", "customers": results, "payment_execution_enabled": False}


def initialize_journal(db, *, credential_scope=None):
    db.execute(
        "CREATE TABLE IF NOT EXISTS provider_scope (id INTEGER PRIMARY KEY CHECK(id=1), "
        "digest TEXT NOT NULL)"
    )
    if credential_scope is not None:
        scope = db.execute("SELECT digest FROM provider_scope WHERE id=1").fetchone()
        if scope is not None and scope[0] != credential_scope:
            raise ValueError("Staging journal credential scope mismatch")
        db.execute(
            "INSERT OR IGNORE INTO provider_scope VALUES (1,?)", (credential_scope,)
        )
        if db.execute("SELECT digest FROM provider_scope WHERE id=1").fetchone()[0] != credential_scope:
            raise ValueError("Staging journal credential scope mismatch")
    db.execute(
        "CREATE TABLE IF NOT EXISTS fixtures (role TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, "
        "state TEXT NOT NULL CHECK(state IN ('new','submitting','verified')), "
        "customer_id TEXT UNIQUE)"
    )
    if "phone" not in {row[1] for row in db.execute("PRAGMA table_info(fixtures)")}:
        db.execute("ALTER TABLE fixtures ADD COLUMN phone TEXT")
        db.execute("UPDATE fixtures SET phone=CASE role WHEN 'buyer' THEN '08000000001' WHEN 'seller' THEN '08000000002' END")
    db.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--state-file", type=Path, default=Path("var/private/payluk/customer-fixtures.db"))
    parser.add_argument("--create-fixtures", action="store_true")
    args = parser.parse_args()
    client = None
    try:
        if args.env_file.stat().st_mode & 0o077:
            raise ValueError()
        values = {}
        for line in args.env_file.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
        config = StagingConfig.from_mapping(values)
        args.state_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            fd = os.open(args.state_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except FileExistsError:
            pass
        if args.state_file.is_symlink() or args.state_file.stat().st_mode & 0o077:
            raise ValueError()
        client = StagingCustomers(config)
        client.fixture_namespace = hashlib.sha256(config.public_key.encode()).hexdigest()
        with sqlite3.connect(args.state_file) as db:
            db.execute("PRAGMA synchronous=FULL")
            initialize_journal(db, credential_scope=hashlib.sha256(
                (config.base_url.rstrip("/") + "\0" + config.secret_key).encode()
            ).hexdigest())
            result = verify_fixtures(db, client, create=args.create_fixtures)
        print(json.dumps(result, indent=2))
        return 0 if all(v["state"] == "verified" for v in result["customers"]) else 1
    except (OSError, ValueError, sqlite3.Error):
        print(json.dumps({"error": "Private staging configuration or journal unavailable"}))
        return 2
    finally:
        if client:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main())

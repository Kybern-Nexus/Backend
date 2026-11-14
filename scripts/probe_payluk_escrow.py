"""Create one unfunded synthetic staging escrow, with a durable no-repeat fence."""

import argparse
import asyncio
import json
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api.infrastructure.payluk import StagingConfig
from api.infrastructure.payluk_api import StagingAPI, PaylukAPIUnavailable, minor_units, identifier
from scripts.verify_payluk_customers import initialize_journal
import hashlib


async def probe(config, db):
    initialize_journal(db, credential_scope=hashlib.sha256(
        (config.base_url.rstrip("/") + "\0" + config.secret_key).encode()
    ).hexdigest())
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS escrow_probe (id INTEGER PRIMARY KEY CHECK(id=1), purpose TEXT NOT NULL, state TEXT NOT NULL, response TEXT)")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT purpose,state,response FROM escrow_probe WHERE id=1").fetchone()
        create = row is None
        if create:
            purpose = "MartsPlaza staging probe " + uuid4().hex
            db.execute("INSERT INTO escrow_probe VALUES(1,?,'submitting',NULL)", (purpose,))
        else:
            purpose = row[0]
        customers = dict(db.execute("SELECT role,customer_id FROM fixtures WHERE state='verified'").fetchall())
        if not customers.get("seller") or not customers.get("buyer"):
            raise ValueError("Verify synthetic fixtures first")
    api = StagingAPI(config)
    try:
        if create:
            record = await api.create_standard(seller_id=customers["seller"], amount_minor=100000, purpose=purpose)
            with db:
                db.execute("UPDATE escrow_probe SET state='created',response=? WHERE id=1", (json.dumps(record.data, default=str),))
        elif row[1] == "created":
            from api.infrastructure.payluk_api import CanonicalRecord
            record = CanonicalRecord(json.loads(row[2]))
        else:
            raise PaylukAPIUnavailable()
        token = record.data.get("paymentToken")
        verified = await api.escrow(token, customer_id=customers["seller"])
        if (
            identifier(verified.data.get("id")) != identifier(record.data.get("id"))
            or verified.data.get("paymentToken") != token
            or verified.data.get("purpose") != purpose
            or verified.data.get("isSeller") is not True
            or minor_units(verified.data.get("amount")) != 100000
        ):
            raise PaylukAPIUnavailable()
        with db:
            db.execute("UPDATE escrow_probe SET response=? WHERE id=1", (json.dumps(verified.data, default=str),))
        return {"environment": "staging", "created_this_run": create,
                "escrow_verified": True, "status": verified.data.get("status"),
                "amount_minor": minor_units(verified.data["amount"]),
                "fee_minor": minor_units(verified.data["fee"]),
                "numeric_merchant_id_present": type(verified.data.get("merchantId")) is int,
                "record_fields": sorted(verified.data), "application_payment_enabled": False}
    finally:
        await api.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--state-file", type=Path, default=Path("var/private/payluk/customer-fixtures.db"))
    args = parser.parse_args()
    try:
        for path in [args.env_file, args.state_file]:
            if path.is_symlink() or path.stat().st_mode & 0o077:
                raise ValueError("Use private staging files")
        values = dict(line.split("=", 1) for line in args.env_file.read_text().splitlines() if line.strip() and not line.startswith("#"))
        with sqlite3.connect(args.state_file) as db:
            db.execute("PRAGMA synchronous=FULL")
            result = asyncio.run(probe(StagingConfig.from_mapping(values), db))
        print(json.dumps(result, indent=2))
        return 0
    except (ValueError, PaylukAPIUnavailable, sqlite3.Error, OSError, KeyError):
        print(json.dumps({"environment": "staging", "state": "reconciliation_required", "application_payment_enabled": False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Probe official SDK session creation using only synthetic staging fixtures."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api.infrastructure.payluk import StagingConfig
from api.infrastructure.payluk_api import StagingAPI
from api.infrastructure.payluk_checkout import StagingCheckout, CheckoutUnavailable
from scripts.verify_payluk_customers import initialize_journal


async def verify(config, db, retry, return_origin):
    initialize_journal(db, credential_scope=hashlib.sha256((config.base_url.rstrip("/") + "\0" + config.secret_key).encode()).hexdigest())
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS checkout_probe(id INTEGER PRIMARY KEY CHECK(id=1),reference TEXT NOT NULL,state TEXT NOT NULL,response TEXT)")
        escrow = db.execute("SELECT response FROM escrow_probe WHERE id=1 AND state='created'").fetchone()
        buyer = db.execute("SELECT customer_id FROM fixtures WHERE role='buyer' AND state='verified'").fetchone()
        if not escrow or not buyer:
            raise ValueError()
        token = json.loads(escrow[0])["paymentToken"]
    api = StagingAPI(config)
    try:
        canonical = await api.escrow(token)
        if canonical.data.get("state") != "AWAITING_PAYMENT" or canonical.data.get("id") != json.loads(escrow[0]).get("id"):
            raise ValueError()
    finally:
        await api.close()
    with db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT reference,state,response FROM checkout_probe WHERE id=1").fetchone()
        if old is None:
            reference = "mp-probe-" + uuid4().hex
            db.execute("INSERT INTO checkout_probe VALUES(?,?,'submitting',NULL)", (1, reference))
        elif old[1] == "created":
            return {"state": "session_created", "environment": "staging", "application_payment_enabled": False}
        elif old[1] == "merchant_inactive" and retry:
            reference = old[0]
            db.execute("UPDATE checkout_probe SET state='submitting' WHERE id=1")
        else:
            return {"state": old[1], "environment": "staging", "application_payment_enabled": False}
    checkout = StagingCheckout(config, return_origin=return_origin)
    try:
        session = await checkout.create_session(token=token, buyer_id=buyer[0], reference=reference, redirect_url=return_origin.rstrip("/") + "/orders")
        with db:
            db.execute("UPDATE checkout_probe SET state='created',response=? WHERE id=1", (session.session,))
        return {"state": "session_created", "environment": "staging", "application_payment_enabled": False}
    except CheckoutUnavailable as exc:
        with db:
            db.execute("UPDATE checkout_probe SET state=? WHERE id=1", (exc.code,))
        return {"state": exc.code, "environment": "staging", "application_payment_enabled": False}
    finally:
        await checkout.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--state-file", type=Path, default=Path("var/private/payluk/customer-fixtures.db"))
    parser.add_argument("--retry-after-activation", action="store_true")
    parser.add_argument("--return-origin", default="http://localhost:3000")
    args = parser.parse_args()
    try:
        for path in [args.env_file, args.state_file]:
            if path.is_symlink() or path.stat().st_mode & 0o077:
                raise ValueError()
        values = dict(line.split("=", 1) for line in args.env_file.read_text().splitlines() if line.strip() and not line.startswith("#"))
        with sqlite3.connect(args.state_file) as db:
            db.execute("PRAGMA synchronous=FULL")
            result = asyncio.run(verify(StagingConfig.from_mapping(values), db, args.retry_after_activation, args.return_origin))
        print(json.dumps(result))
        return 0 if result["state"] == "session_created" else 2
    except Exception:
        print(json.dumps({"state": "reconciliation_required", "application_payment_enabled": False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

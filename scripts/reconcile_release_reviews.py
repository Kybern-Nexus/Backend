"""Read-only listing by default; --apply performs fresh GET-only provider reconciliation.
Never submits a release/payout or clears a hold from operator assertion alone.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True, help="Exact store name")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Recheck Payluk and reconcile matching local release evidence",
    )
    args = parser.parse_args()
    from api.v1.database import registry  # noqa: F401
    from api.v1.database.db import SessionLocal
    from api.v1.app.store.models.store_model import Store
    from api.modules.commerce.orchestration_models import FinanceCase
    from api.modules.commerce.release_reconciliation import reconcile
    from sqlalchemy import select

    with SessionLocal() as db:
        stores = list(db.scalars(select(Store).where(Store.store_name == args.store)))
        if len(stores) != 1:
            raise SystemExit("Choose a unique exact store name; no changes made.")
        cases = list(
            db.scalars(
                select(FinanceCase).where(
                    FinanceCase.store_id == stores[0].id,
                    FinanceCase.target_kind == "release",
                    FinanceCase.financial_hold.is_(True),
                )
            )
        )
        entries = [(c.id, c.reason, c.state) for c in cases]
    for case_id, reason, state in entries:
        result = (
            asyncio.run(reconcile(SessionLocal, case_id))
            if args.apply
            else {"status": state, "reason": reason, "changed": False}
        )
        print(json.dumps({"store": args.store, **result}))
    if not entries:
        print(json.dumps({"store": args.store, "active_release_holds": 0}))


if __name__ == "__main__":
    main()

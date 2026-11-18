"""Record one actual test merchant commission receipt; never send a payment."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order-reference", required=True)
    parser.add_argument("--commission-reference", required=True)
    args = parser.parse_args()
    try:
        from api.infrastructure.payluk_commissions import reconcile
        from api.v1.database import registry  # noqa: F401
        from api.v1.database.db import SessionLocal
        from api.v1.utils.config import settings

        result = asyncio.run(
            reconcile(
                SessionLocal,
                args.order_reference,
                args.commission_reference,
                config=settings,
            )
        )
        print(json.dumps(result, indent=2))
        return 0 if result["state"] == "recorded" else 2
    except Exception:  # noqa: BLE001 - sanitize provider/configuration exceptions at CLI boundary
        print(
            "Commission reconciliation unavailable; no provider payment was initiated.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

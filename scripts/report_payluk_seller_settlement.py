"""Local operator preflight by public order reference. No provider I/O or writes."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order-reference", required=True)
    args = parser.parse_args()
    try:
        from api.infrastructure.payluk_seller_settlement import inspect_order
        from api.v1.database import registry  # noqa: F401
        from api.v1.database.db import SessionLocal
        from api.v1.utils.config import settings

        terms = inspect_order(SessionLocal, args.order_reference, config=settings)
        print(json.dumps(terms.report(), indent=2))
        return 0
    except Exception:
        print(
            "Seller settlement preflight unavailable; no financial action was taken.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

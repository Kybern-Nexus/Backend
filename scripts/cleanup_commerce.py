"""Preview expired checkout cleanup by default; --apply commits bounded deletion."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api.v1.database import registry  # noqa: F401
from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings
from api.modules.commerce.retention import cleanup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with SessionLocal.begin() as db:
        result = cleanup(
            db,
            retention_days=settings.COMMERCE_RETENTION_DAYS,
            limit=settings.COMMERCE_RETENTION_BATCH_SIZE,
            dry_run=not args.apply,
        )
    print(json.dumps(result))


if __name__ == "__main__":
    main()

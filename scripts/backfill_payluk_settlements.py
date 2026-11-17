"""Project one bounded batch of authenticated test settlement history; no provider IO."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy.exc import SQLAlchemyError
from api.v1.database import registry  # noqa: F401
from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings
from api.infrastructure.payluk_settlement_guard import backfill_settlements


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=100)
    args = parser.parse_args()
    try:
        with SessionLocal.begin() as db:
            count = backfill_settlements(db, config=settings, limit=args.limit)
        print(json.dumps({'projected': count, 'repeat_until_zero': True}))
    except (ValueError, SQLAlchemyError):
        print('Settlement backfill stopped; no batch changes committed. Review configuration/evidence privately.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

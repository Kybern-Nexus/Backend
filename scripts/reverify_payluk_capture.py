"""Trusted staging maintenance only; queues canonical reads, never marks money paid."""
import argparse
import json
import sys
from pathlib import Path
from uuid import UUID
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from api.v1.database import registry  # noqa: F401
from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings
from api.infrastructure.payluk_review import request_reverification, REASONS
from api.infrastructure.payluk_capture import CaptureNeedsReview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--attempt-id', type=UUID, required=True, help='Internal backend attempt, never a provider checkout reference')
    parser.add_argument('--command-id', type=UUID, required=True, help='Reuse the same command on an uncertain response')
    parser.add_argument('--expected-generation', type=UUID, required=True)
    parser.add_argument('--operator-ref', required=True, help='Accountable maintenance operator/change-ticket reference, never a secret')
    parser.add_argument('--reason', choices=sorted(REASONS), required=True)
    args = parser.parse_args()
    try:
        with SessionLocal.begin() as db:
            row = request_reverification(db, args.attempt_id, command_id=args.command_id,
                expected_generation=args.expected_generation, operator_ref=args.operator_ref,
                reason=args.reason, config=settings)
            result = {'status': 'reverification_requested', 'generation': str(row.new_generation)}
    except (CaptureNeedsReview, HTTPException):
        print('Re-verification is unavailable for this state, command or staging configuration.', file=sys.stderr)
        return 2
    except SQLAlchemyError:
        print('Database acknowledgement unavailable. Inspect the result or retry the same command ID; do not create a new command.', file=sys.stderr)
        return 3
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

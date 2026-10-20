"""Privileged operator CLI; future support UI must supply authenticated identity/RBAC.

OS/database access is the trust boundary here. Actor IDs record attribution, not
identity proof. Never expose this module directly as a public endpoint.
"""

import argparse
import json
from uuid import UUID
from sqlalchemy import select
from api.v1.database.db import SessionLocal
from .models import OutboxEvent
from .service import replay


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    failures = commands.add_parser("failures")
    failures.add_argument(
        "--limit", type=int, default=50, choices=range(1, 1001), metavar="1..1000"
    )
    retry = commands.add_parser("replay")
    retry.add_argument("--event-id", type=UUID, required=True)
    retry.add_argument("--actor-id", type=UUID, required=True)
    retry.add_argument("--reason-code", required=True)
    retry.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if args.command == "replay" and not args.execute:
        print("Dry run: replay requires --execute and an authorized operator identity.")
        return
    try:
        with SessionLocal.begin() as db:
            if args.command == "failures":
                rows = db.execute(
                    select(OutboxEvent)
                    .where(OutboxEvent.status == "dead")
                    .order_by(OutboxEvent.available_at, OutboxEvent.id)
                    .limit(args.limit)
                ).scalars()
                print(
                    json.dumps(
                        [
                            {
                                "event_id": str(r.id),
                                "event_type": r.event_type,
                                "publish_attempts": r.publish_attempts,
                                "handler_attempts": r.handler_attempts,
                                "last_error_class": r.last_error_class,
                            }
                            for r in rows
                        ]
                    )
                )
            else:
                replay(
                    db,
                    args.event_id,
                    actor_id=args.actor_id,
                    reason_code=args.reason_code,
                )
        if args.command == "replay":
            print("Replay committed with an audit record.")
    except Exception:
        raise SystemExit(
            "Operation failed; inspect authorized database diagnostics without exposing private error bodies."
        ) from None


if __name__ == "__main__":
    main()

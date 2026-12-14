"""Read-only matching of stored test callbacks to a claim-probe escrow digest."""

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--escrow-digest", required=True)
    parser.add_argument(
        "--since", help="Timezone-aware ISO timestamp; defaults to 72 hours ago"
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{64}", args.escrow_digest):
        parser.error("Use the probe report's correlation digest")
    since = (
        datetime.fromisoformat(args.since.replace("Z", "+00:00"))
        if args.since
        else datetime.now(timezone.utc) - timedelta(hours=72)
    )
    if since.tzinfo is None:
        parser.error("Timestamp must include its timezone")
    from sqlalchemy import select

    from api.infrastructure.payluk import runtime_config
    from api.infrastructure.payluk_models import PaylukWebhookIntake as Intake
    from api.infrastructure.payluk_persistence import read_notification
    from api.v1.database.db import SessionLocal
    from api.v1.utils.config import settings

    if runtime_config(settings).environment != "test":
        raise ValueError("Claim diagnostics require test configuration")
    matches, unreadable = [], 0
    with SessionLocal() as db:
        rows = list(
            db.scalars(
                select(Intake)
                .where(
                    Intake.environment == "test",
                    Intake.merchant_id == settings.PAYLUK_MERCHANT_ID,
                    Intake.created_at >= since,
                    Intake.event.like("escrow.%"),
                )
                .order_by(Intake.created_at.desc())
                .limit(2000)
            )
        )
        for row in rows:
            try:
                payload = json.loads(read_notification(row, settings))
                data = payload.get("data", {})
                token = data.get("paymentToken")
                if (
                    not isinstance(token, str)
                    or hashlib.sha256(token.encode()).hexdigest() != args.escrow_digest
                ):
                    continue
                matches.append(
                    {
                        "event": row.event,
                        "received_at": row.created_at.isoformat(),
                        "last_seen_at": row.last_seen_at.isoformat(),
                        "duplicates": row.duplicates,
                        "intake_state": row.state,
                        "escrow_state": data.get("state")
                        if data.get("state") in {"OPENED", "CLOSED", "AWAITING_PAYMENT"}
                        else None,
                        "escrow_status": data.get("status")
                        if data.get("status")
                        in {
                            "PENDING",
                            "ONGOING",
                            "CLAIMED",
                            "DISPUTED",
                            "INVESTIGATING",
                            "COMPLETED",
                            "SPLIT",
                            "REFUNDED",
                        }
                        else None,
                    }
                )
            except (ValueError, TypeError, AttributeError):
                unreadable += 1
    print(
        json.dumps(
            {
                "environment": "test",
                "read_only": True,
                "rows_scanned": len(rows),
                "scan_truncated": len(rows) == 2000,
                "unreadable_rows": unreadable,
                "matching_authenticated_intakes": matches,
                "note": "Stored callback evidence; no provider request, replay or financial change.",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print(
            json.dumps(
                {
                    "environment": "test",
                    "error": "Webhook evidence unavailable; no financial action performed",
                }
            )
        )
        raise SystemExit(1) from None

"""Local operator-only review summary; never prints webhook/customer/bank payloads."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd() if __file__ == "<stdin>" else Path(__file__).resolve().parents[1]))


def main():
    from sqlalchemy import select, func
    from api.infrastructure.payluk_models import PaylukWebhookIntake as Intake
    from api.v1.database.db import SessionLocal
    from api.v1.utils.config import settings
    if settings.ENVIRONMENT == "production":
        print(json.dumps({"error": "Staging discovery is unavailable"}))
        return 1
    with SessionLocal() as db:
        rows = db.execute(select(Intake.merchant_id, Intake.event, func.count(), func.max(Intake.last_seen_at)).where(
            Intake.environment == "test", Intake.state == "review",
        ).group_by(Intake.merchant_id, Intake.event).order_by(func.max(Intake.last_seen_at).desc()).limit(20)).all()
    print(json.dumps({"review_candidates": [{"merchant_id": merchant, "event": event,
        "records": count, "last_seen_at": last.isoformat()} for merchant, event, count, last in rows],
        "note": "Review only; no automatic account adoption or financial authority."}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

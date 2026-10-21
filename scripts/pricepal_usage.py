"""Read aggregate UTC usage; optionally redact old completed interpretation results.

Use the same server-only database settings as the worker. No provider requests,
customer text, keys or individual identifiers are printed. Estimates are not bills.
"""

import argparse
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--day", type=date.fromisoformat, help="UTC date YYYY-MM-DD; default today"
    )
    parser.add_argument(
        "--prune-results",
        action="store_true",
        help="Redact one batch under configured retention policy",
    )
    parser.add_argument(
        "--provider-invoice-microusd",
        type=int,
        help="Optional same-day/project invoice total for comparison only",
    )
    args = parser.parse_args()
    if (
        args.provider_invoice_microusd is not None
        and args.provider_invoice_microusd < 0
    ):
        parser.error("Invoice amount must be nonnegative")
    from api.v1.database import registry  # noqa: F401
    from api.v1.database.db import SessionLocal
    from api.v1.utils.config import settings
    from api.modules.dialogue.provider import configured_limits
    from api.modules.dialogue.usage import snapshot, prune_results

    with SessionLocal.begin() as db:
        report = snapshot(db, configured_limits(settings), day=args.day)
        if args.prune_results:
            report["redacted_results"] = prune_results(
                db, retention_days=settings.PRICEPAL_MODEL_RESULT_RETENTION_DAYS
            )
    if args.provider_invoice_microusd is not None:
        report["invoice_microusd"] = args.provider_invoice_microusd
        report["invoice_minus_known_estimate_microusd"] = (
            args.provider_invoice_microusd - report["estimated_reported_microusd"]
        )
        report["comparison_note"] = (
            "Check project scope, UTC date, missing usage, external calls, credits and price changes; not proof of reconciliation."
        )
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()

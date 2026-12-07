"""Operator-only trusted waitlist import; private data never appears in output."""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Commit validated records; default rolls back",
    )
    parser.add_argument(
        "--format", choices=["canonical", "waitlist-volume"], default="canonical"
    )
    parser.add_argument(
        "--reconcile-known-activations",
        action="store_true",
        help="Link verified existing merchants using original known activation dates",
    )
    parser.add_argument(
        "--expected-count", type=int, help="Reject an unexpected snapshot row count"
    )
    args = parser.parse_args()
    if args.file.stat().st_size > 2 * 1024 * 1024:
        raise SystemExit("Waitlist input must be at most 2 MiB")
    try:
        rows = json.loads(args.file.read_text())
    except (ValueError, UnicodeError):
        raise SystemExit("Waitlist input must be valid UTF-8 JSON") from None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
        raise SystemExit("Provide 1–10000 waitlist records")
    if args.expected_count is not None and len(rows) != args.expected_count:
        raise SystemExit("Snapshot row count differs from the expected count")
    from api.modules.commerce.waitlist_import import (
        reconcile_known_activation,
        volume_records,
    )

    if args.format == "waitlist-volume":
        try:
            rows = volume_records(rows)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    results = {}
    from api.modules.commerce.benefits import record_waitlist_entry
    from api.v1.database import registry  # noqa: F401
    from api.v1.database.db import SessionLocal

    with SessionLocal() as db:
        try:
            for index, row in enumerate(rows, 1):
                try:
                    if not isinstance(row, dict) or set(row) != {
                        "email",
                        "joined_at",
                        "source_ref",
                    }:
                        raise ValueError()
                    record_waitlist_entry(
                        db,
                        email=row["email"],
                        joined_at=datetime.fromisoformat(row["joined_at"]),
                        source_ref=row["source_ref"],
                    )
                    if args.reconcile_known_activations:
                        state = reconcile_known_activation(db, row["email"])
                        results[state] = results.get(state, 0) + 1
                except (ValueError, TypeError, AttributeError):
                    raise ValueError(
                        f"Waitlist row {index} failed validation or conflicts with recorded provenance"
                    ) from None
            if args.apply:
                db.commit()
            else:
                db.rollback()
        except ValueError as error:
            db.rollback()
            raise SystemExit(str(error)) from None
    if results:
        print(json.dumps({"activation_reconciliation": results}, sort_keys=True))
    print(
        f"Validated {len(rows)} waitlist records; "
        + ("committed." if args.apply else "rolled back (dry run).")
    )


if __name__ == "__main__":
    main()

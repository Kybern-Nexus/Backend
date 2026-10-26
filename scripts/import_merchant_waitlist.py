"""Operator-only trusted waitlist import; private data never appears in output."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Commit validated records; default rolls back",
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
    from api.v1.database import registry  # noqa: F401
    from api.v1.database.db import SessionLocal
    from api.modules.commerce.benefits import record_waitlist_entry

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
    print(
        f"Validated {len(rows)} waitlist records; "
        + ("committed." if args.apply else "rolled back (dry run).")
    )


if __name__ == "__main__":
    main()

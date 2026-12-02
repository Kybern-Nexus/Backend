"""Restore loopback synthetic backend_verify into a disposable, quarantined database."""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--postgres-container",
        default=os.environ.get("TEST_POSTGRES_CONTAINER", "backend-postgres"),
    )
    args = parser.parse_args()
    from verification.isolation import isolated_environment

    os.environ.update(isolated_environment(os.environ))
    from api.v1.database.db import engine
    from verification.database_restore import restored_database

    try:
        with restored_database(engine, container=args.postgres_container) as (
            _,
            report,
        ):
            pass
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
    except Exception as error:
        # Neither credentials, SQL records nor tool stderr belong in this report.
        print(json.dumps({"result": "failed", "error_type": type(error).__name__}))
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

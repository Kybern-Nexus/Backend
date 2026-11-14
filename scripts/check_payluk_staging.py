"""Read-only access check: never creates customers, escrows or payments."""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.infrastructure.payluk import StagingConfig, probe_staging


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="Private KEY=value file; otherwise use environment")
    args = parser.parse_args()
    try:
        values = dict(os.environ)
        if args.env_file:
            if args.env_file.stat().st_mode & 0o077:
                raise ValueError("Private configuration permissions required")
            for line in args.env_file.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    key, value = line.split("=", 1)
                    values[key.strip()] = value.strip().strip("\"'")
        result = probe_staging(StagingConfig.from_mapping(values))
    except (ValueError, OSError):
        print(json.dumps({"error": "Invalid or inaccessible private staging configuration"}))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["read_access_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

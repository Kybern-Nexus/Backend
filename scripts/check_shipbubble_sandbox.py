"""Read-only Shipbubble check; no address charges, funding or shipment creation."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api.infrastructure.shipbubble import SandboxConfig, probe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    args = parser.parse_args()
    try:
        path = args.env_file
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise ValueError("Private configuration required")
        values = {}
        for line in path.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
        result = probe(
            SandboxConfig(
                values.get("SHIPBUBBLE_API_KEY", ""),
                values.get("SHIPBUBBLE_API_BASE_URL", "https://api.shipbubble.com/v1"),
            )
        )
    except (ValueError, OSError):
        print(
            json.dumps(
                {"error": "Invalid or inaccessible private sandbox configuration"}
            )
        )
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["read_access_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

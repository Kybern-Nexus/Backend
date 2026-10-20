"""Generate local-only Compose credentials without displaying or overwriting them."""

import os
from pathlib import Path
import secrets


def initialize(path: Path) -> bool:
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "w") as stream:
        for name in ["MP_SIGNING_KEY", "MP_BROKER_PASSWORD", "MP_GRAFANA_PASSWORD"]:
            stream.write(name + "=" + secrets.token_hex(32) + "\n")
    return True


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / ".env.compose"
    print(
        "Created ignored .env.compose with local-only credentials."
        if initialize(path)
        else "Existing .env.compose preserved."
    )

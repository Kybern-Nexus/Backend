"""Generate local-only Compose credentials without displaying or overwriting them."""

import os
from pathlib import Path
import secrets
import base64
import json


def initialize(path: Path) -> bool:
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        # Preserve existing credentials; add a dedicated feature key once.
        with path.open() as stream:
            present = any(
                line.startswith("MP_CONVERSATION_ENCRYPTION_KEYS=")
                and line.partition("=")[2].strip()
                for line in stream
            )
        if not present:
            with path.open("a") as stream:
                stream.write(
                    "\nMP_CONVERSATION_ENCRYPTION_KEYS='"
                    + json.dumps(
                        {"v1": base64.b64encode(secrets.token_bytes(32)).decode()}
                    )
                    + "'\n"
                )
        return False
    with os.fdopen(descriptor, "w") as stream:
        for name in ["MP_SIGNING_KEY", "MP_BROKER_PASSWORD", "MP_GRAFANA_PASSWORD"]:
            stream.write(name + "=" + secrets.token_hex(32) + "\n")
        stream.write(
            "MP_CONVERSATION_ENCRYPTION_KEYS='"
            + json.dumps({"v1": base64.b64encode(secrets.token_bytes(32)).decode()})
            + "'\n"
        )
    return True


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / ".env.compose"
    print(
        "Created ignored .env.compose with local-only credentials."
        if initialize(path)
        else "Existing credentials preserved; conversation key initialized if missing."
    )

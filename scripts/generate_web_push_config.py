"""Generate local Compose VAPID/encryption keys without printing secret values."""

import argparse
import base64
import json
import os
import re
import secrets
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def encoded(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--subject", required=True, help="A monitored mailto: contact for push services"
    )
    parser.add_argument("--output", type=Path, default=Path(".env.push"))
    args = parser.parse_args()
    if not re.fullmatch(
        r"mailto:[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", args.subject
    ):
        parser.error("Use a monitored mailto: email contact")
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    content = "\n".join(
        [
            "# Private local settings. Do not commit or share this file.",
            "MP_WEB_PUSH_REGISTRATION_ENABLED=true",
            "MP_WEB_PUSH_DELIVERY_ENABLED=true",
            "MP_WEB_PUSH_VAPID_PUBLIC_KEY=" + encoded(public),
            "MP_WEB_PUSH_VAPID_PRIVATE_KEY="
            + encoded(key.private_numbers().private_value.to_bytes(32, "big")),
            "MP_WEB_PUSH_VAPID_SUBJECT=" + args.subject,
            "MP_WEB_PUSH_ACTIVE_KEY_ID=v1",
            "MP_WEB_PUSH_ENCRYPTION_KEYS="
            + json.dumps(
                {"v1": base64.b64encode(secrets.token_bytes(32)).decode()},
                separators=(",", ":"),
            ),
            "",
        ]
    )
    try:
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        parser.error(
            "Output already exists; preserve existing keys or select another output path"
        )
    with os.fdopen(fd, "w") as target:
        target.write(content)
    print("Created private Web Push config:", args.output)
    print("Use alongside .env.compose; keep this file out of version control.")


if __name__ == "__main__":
    main()

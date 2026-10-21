"""Read-only development check; enter passwords only at the interactive prompt."""

from pathlib import Path
import sys
import getpass
import json

sys.path.insert(0, str(Path.cwd()))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    if not sys.stdin.isatty():
        raise SystemExit(
            "Run interactively; do not pass credentials as arguments or pipe them."
        )
    from api.v1.utils.config import settings

    if settings.ENVIRONMENT != "development" or settings.DB_HOST not in {
        "localhost",
        "127.0.0.1",
        "::1",
        "postgres",
    }:
        raise SystemExit("This check is restricted to a local development database.")
    from api.v1.database import registry  # noqa: F401
    from api.v1.database.db import SessionLocal
    from api.v1.app.user.models.user_model import User
    from api.v1.utils.passwords import pwd_context
    from sqlalchemy import select

    email = input("Account email (local only): ").strip().lower()
    password = getpass.getpass("Password (hidden; never logged): ")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        matched = False
        if user and user.hashed_password:
            try:
                matched = pwd_context.verify(password, user.hashed_password)
            except (ValueError, TypeError):
                pass
        print(
            json.dumps(
                {
                    "account_found": user is not None,
                    "password_matches": matched,
                    "email_verified": bool(user and user.email_verified),
                    "account_active": bool(user and user.is_active),
                    "account_deleted": bool(user and user.deleted_at),
                },
                indent=2,
            )
        )
    print(
        "No account changes made. Share only the boolean results, never your password."
    )


if __name__ == "__main__":
    main()

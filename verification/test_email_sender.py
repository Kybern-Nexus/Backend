"""SMTP transport selection; no real mail provider traffic."""

import asyncio
from types import SimpleNamespace
from pydantic import SecretStr
import pytest
from api.v1.utils import email_sender


@pytest.mark.parametrize("security", ["none", "tls", "starttls"])
def test_transport_and_optional_auth(monkeypatch, security):
    authenticated = security != "none"
    config = SimpleNamespace(
        SMTP_HOST="mailpit", SMTP_PORT=1025, SMTP_SECURITY=security,
        SMTP_FROM="no-reply@example.test",
        SMTP_USER="smtp-user" if authenticated else "",
        SMTP_PASS=SecretStr("synthetic-password" if authenticated else ""),
        IO_TIMEOUT_SECONDS=10, SERVICE_CA_FILE=None,
    )
    monkeypatch.setattr(email_sender, "settings", config)
    captured = []

    async def send(message, **options):
        captured.append((message, options))

    monkeypatch.setattr(email_sender.aiosmtplib, "send", send)
    assert asyncio.run(email_sender.send_email("buyer@example.test", "Verify", "link"))
    message, options = captured[0]
    assert message["From"] == config.SMTP_FROM
    assert options["use_tls"] == (security == "tls")
    assert options["start_tls"] == (security == "starttls")
    assert options["validate_certs"] is True
    assert options["username"] == (config.SMTP_USER or None)
    assert options["password"] == (config.SMTP_PASS.get_secret_value() or None)


def test_failed_transport_does_not_log_mail_or_credentials(monkeypatch, caplog):
    config = SimpleNamespace(
        SMTP_HOST="mailpit", SMTP_PORT=1025, SMTP_SECURITY="none",
        SMTP_FROM="no-reply@example.test", SMTP_USER="", SMTP_PASS=SecretStr(""),
        IO_TIMEOUT_SECONDS=10, SERVICE_CA_FILE=None,
    )
    monkeypatch.setattr(email_sender, "settings", config)

    async def fail(*args, **kwargs):
        raise RuntimeError("PRIVATE-SMTP-ERROR")

    monkeypatch.setattr(email_sender.aiosmtplib, "send", fail)
    assert not asyncio.run(email_sender.send_email("private@example.test", "Verify", "PRIVATE-TOKEN"))
    assert "SMTP delivery failed" in caplog.text
    assert "PRIVATE" not in caplog.text

"""Definitive SMTP rejections retry safely; transport ambiguity does not."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import aiosmtplib
import pytest
from pydantic import SecretStr

from api.modules.notifications import smtp


@pytest.mark.parametrize(
    "error,expected",
    [
        (None, "accepted"),
        (aiosmtplib.SMTPConnectError("unreachable"), "retry"),
        (aiosmtplib.SMTPResponseException(450, "private transient response"), "retry"),
        (aiosmtplib.SMTPResponseException(550, "private refusal"), "failed"),
        (TimeoutError("private transport state"), "uncertain"),
        (aiosmtplib.SMTPServerDisconnected("private disconnect"), "uncertain"),
    ],
)
def test_smtp_outcomes_and_stable_message_id(monkeypatch, caplog, error, expected):
    monkeypatch.setattr(
        smtp,
        "settings",
        SimpleNamespace(
            SMTP_FROM="updates@example.test",
            SMTP_USER="",
            SMTP_HOST="mailpit",
            SMTP_PORT=1025,
            SMTP_SECURITY="none",
            SMTP_PASS=SecretStr(""),
            IO_TIMEOUT_SECONDS=10,
            SERVICE_CA_FILE=None,
        ),
    )
    send = AsyncMock(side_effect=error)
    monkeypatch.setattr(smtp.aiosmtplib, "send", send)
    ident = uuid4()
    assert (
        asyncio.run(
            smtp.send("buyer@example.test", "Safe update", "No private price", ident)
        )
        == expected
    )
    message = send.call_args.args[0]
    sender = smtp.settings.SMTP_FROM or smtp.settings.SMTP_USER
    expected_domain = sender.rsplit("@", 1)[1].strip(" >") if "@" in sender else "martsplaza.com"
    assert message["Message-ID"] == f"<notification-{ident}@{expected_domain}>"
    assert send.call_args.kwargs["validate_certs"]
    assert "private" not in caplog.text

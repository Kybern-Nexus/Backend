"""SMTP outcomes distinguish definitive rejections from ambiguous transport loss."""

from email.message import EmailMessage

import aiosmtplib

from api.v1.utils.config import settings
from api.v1.utils.email_template import render_martsplaza_email


async def send(recipient, title, body, delivery_id, href=None):
    sender = settings.SMTP_FROM or settings.SMTP_USER
    if not sender or not settings.SMTP_HOST:
        return "retry"
    sender_domain = (
        sender.rsplit("@", 1)[1].strip(" >") if "@" in sender else "martsplaza.com"
    )
    base_url = (getattr(settings, "FRONTEND_URL", "") or "").rstrip("/")
    target_path = href if isinstance(href, str) and href.startswith("/") else "/notifications"
    cta_url = f"{base_url}{target_path}" if base_url else None
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = sender, recipient, title
    message["Message-ID"] = f"<notification-{delivery_id}@{sender_domain}>"
    plain_body = (
        body
        + (f"\n\nOpen in MartsPlaza: {cta_url}" if cta_url else "")
        + "\n\nSign in to MartsPlaza and open Your updates to view the current details."
    )
    message.set_content(plain_body)
    message.add_alternative(
        render_martsplaza_email(
            title,
            plain_body,
            cta_url=cta_url,
            footer_reason="You're receiving this email because you have an account on MartsPlaza",
        ),
        subtype="html",
    )
    try:
        await aiosmtplib.send(
            message,
            hostname=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            use_tls=settings.SMTP_SECURITY == "tls",
            start_tls=settings.SMTP_SECURITY == "starttls",
            timeout=settings.IO_TIMEOUT_SECONDS,
            validate_certs=True,
            cert_bundle=settings.SERVICE_CA_FILE,
            username=settings.SMTP_USER or None,
            password=settings.SMTP_PASS.get_secret_value() or None,
        )
        return "accepted"
    except aiosmtplib.SMTPConnectError:
        return "retry"
    except aiosmtplib.SMTPResponseException as error:
        return "retry" if 400 <= error.code < 500 else "failed"
    except aiosmtplib.SMTPRecipientsRefused as error:
        return (
            "retry"
            if error.recipients
            and all(400 <= item.code < 500 for item in error.recipients)
            else "failed"
        )
    except (aiosmtplib.SMTPException, OSError, TimeoutError):
        # Includes timeout/disconnect after DATA, where delivery may have occurred.
        # Never log exception bodies: they can contain recipient/content/credentials.
        return "uncertain"

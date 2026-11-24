from email.message import EmailMessage
import aiosmtplib
import logging
from .config import settings
from .email_template import render_martsplaza_email

logger = logging.getLogger(__name__)

async def send_email(
    to_email: str,
    subject: str,
    body: str,
    *,
    cta_url: str | None = None,
    cta_label: str | None = None,
):
    sender = settings.SMTP_FROM or settings.SMTP_USER
    if not settings.SMTP_HOST or not sender:
        logger.warning("SMTP is not configured; email was not sent")
        return False
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)
    message.add_alternative(
        render_martsplaza_email(subject, body, cta_url=cta_url, cta_label=cta_label),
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
            password=settings.SMTP_PASS.get_secret_value() or None
        )
        logger.info("Email accepted by configured SMTP server")
        return True
    except Exception:
        logger.error("SMTP delivery failed")
        return False

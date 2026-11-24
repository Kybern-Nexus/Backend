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
    footer_reason: str | None = None,
):
    sender = settings.SMTP_FROM or settings.SMTP_USER
    if not settings.SMTP_HOST or not sender:
        logger.warning("SMTP is not configured; email was not sent")
        return False
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to_email
    message["Subject"] = subject
    plain_body = f"{body.rstrip()}\n\n{cta_url}" if cta_url and cta_url not in body else body
    message.set_content(plain_body)
    logo_url = (
        f"{settings.FRONTEND_URL.rstrip('/')}/assets/orange-mark.png"
        if getattr(settings, "FRONTEND_URL", None)
        else None
    )
    html_kwargs = {
        "cta_url": cta_url,
        "cta_label": cta_label,
        "logo_url": logo_url,
    }
    if footer_reason:
        html_kwargs["footer_reason"] = footer_reason
    message.add_alternative(
        render_martsplaza_email(subject, body, **html_kwargs),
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

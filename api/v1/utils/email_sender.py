from email.message import EmailMessage
import aiosmtplib
import logging
from .config import settings

logger = logging.getLogger(__name__)
SMTP_HOST = settings.SMTP_HOST
SMTP_PORT = settings.SMTP_PORT
SMTP_USER = settings.SMTP_USER
SMTP_PASS = settings.SMTP_PASS.get_secret_value()

async def send_email(to_email: str, subject: str, body: str):
    if not SMTP_USER or not SMTP_PASS:
        return False
    message = EmailMessage()
    message["From"] = SMTP_USER
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)

    try:
        await aiosmtplib.send(
            message,
            hostname=SMTP_HOST,
            port=SMTP_PORT,
            use_tls=settings.SMTP_SECURITY == "tls",
            start_tls=settings.SMTP_SECURITY == "starttls",
            timeout=settings.IO_TIMEOUT_SECONDS,
            validate_certs=True,
            cert_bundle=settings.SERVICE_CA_FILE,
            username=SMTP_USER,
            password=SMTP_PASS
        )
        logger.info("Email accepted by configured SMTP server")
        return True
    except Exception as e:
        logger.error("SMTP delivery failed")
        return False

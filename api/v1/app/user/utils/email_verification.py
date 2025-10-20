"""email verification resource module."""

from email.mime.text import MIMEText
import smtplib


def send_verification_email(to_email: str, link: str):
    """send verification email to newly registered users."""
    sender_email = "your@email.com"
    subject = "Verify your email"
    body = f"Click the link to verify your email: {link}"

    msg = MIMEText(body)
    msg["Subject"] = subject
    msg["From"] = sender_email
    msg["To"] = to_email

    with smtplib.SMTP("smtp.yourprovider.com", 587) as server:
        server.starttls()
        server.login("your@email.com", "your-password")
        server.sendmail(sender_email, to_email, msg.as_string())

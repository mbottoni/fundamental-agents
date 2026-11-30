"""
Email service.

When SMTP is configured, sends real emails.
Otherwise, logs the message to the console (dev mode).
"""

import logging
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from .config import settings

logger = logging.getLogger("stock_analyzer.email")

# For each step, so that an email service that stops answering cannot hold a
# request for ever.
TIMEOUT_SECONDS = 15


def _smtp_configured() -> bool:
    return bool(settings.SMTP_HOST and settings.SMTP_USER and settings.SMTP_PASSWORD)


def can_deliver() -> bool:
    """
    Whether a message goes anywhere a person can read it: an inbox, or the
    console in development. In production without SMTP it goes nowhere, so
    nothing may say that it was sent.
    """
    return _smtp_configured() or not settings.is_production


def deliver(to: str, subject: str, html_body: str) -> None:
    """Send one email with the current settings. Raises if it is not accepted."""
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = formataddr((settings.EMAILS_FROM_NAME, settings.EMAILS_FROM_ADDRESS))
    msg["To"] = to
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP(
        settings.SMTP_HOST, settings.SMTP_PORT, timeout=TIMEOUT_SECONDS
    ) as server:
        # The default does not check the certificate, and the next line sends
        # the password.
        server.starttls(context=ssl.create_default_context())
        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.sendmail(settings.EMAILS_FROM_ADDRESS, to, msg.as_string())


def _send_email(to: str, subject: str, html_body: str) -> None:
    """Send an email via SMTP or log it in dev mode."""
    if not _smtp_configured():
        if settings.is_production:
            # The body carries a reset or verification token. In development
            # printing it is how a link gets clicked; in production it would
            # put working account-takeover links in the log.
            logger.warning(
                "Email not sent (SMTP is not configured): subject='%s'. "
                "By hand: python -m app.manage verify <email>, or reset-link <email>",
                subject,
            )
            return
        logger.info(
            "📧 [DEV MODE] Email to=%s subject='%s'\n%s",
            to, subject, html_body,
        )
        return

    try:
        deliver(to, subject, html_body)
        logger.info("Email sent: %s", subject)
    except Exception as e:
        # Not the address, or the error's text, which can hold it.
        logger.error("Failed to send email '%s': %s", subject, type(e).__name__)


def password_reset_url(token: str) -> str:
    return f"{settings.FRONTEND_URL}/reset-password?token={token}"


def send_password_reset_email(email: str, token: str) -> None:
    """Send a password reset link."""
    reset_url = password_reset_url(token)
    html = f"""
    <h2>Password Reset</h2>
    <p>You requested a password reset for your StockAnalyzer AI account.</p>
    <p><a href="{reset_url}" style="background:#3b82f6;color:white;padding:12px 24px;
       text-decoration:none;border-radius:8px;display:inline-block;">
       Reset Password</a></p>
    <p>This link expires in 1 hour. If you didn't request this, you can ignore this email.</p>
    <p style="color:#666;font-size:12px;">Or paste this link: {reset_url}</p>
    """
    _send_email(email, "Reset your password — StockAnalyzer AI", html)


def send_email_verification(email: str, token: str) -> None:
    """Send an email verification link."""
    verify_url = f"{settings.FRONTEND_URL}/verify-email?token={token}"
    html = f"""
    <h2>Verify Your Email</h2>
    <p>Welcome to StockAnalyzer AI! Please verify your email address.</p>
    <p><a href="{verify_url}" style="background:#3b82f6;color:white;padding:12px 24px;
       text-decoration:none;border-radius:8px;display:inline-block;">
       Verify Email</a></p>
    <p>This link expires in 24 hours.</p>
    <p style="color:#666;font-size:12px;">Or paste this link: {verify_url}</p>
    """
    _send_email(email, "Verify your email — StockAnalyzer AI", html)

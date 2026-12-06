from __future__ import annotations

import logging
from pathlib import Path

import aiosmtplib
from email.message import EmailMessage

from app.core.config import Settings

logger = logging.getLogger(__name__)


def _write_outbox(settings: Settings, *, to_email: str, html_body: str) -> str:
    outbox = Path(settings.MAIL_OUTBOX_DIR)
    outbox.mkdir(parents=True, exist_ok=True)
    safe_name = to_email.replace("@", "_at_").replace("/", "_")
    path = outbox / f"{safe_name}.html"
    path.write_text(html_body, encoding="utf-8")
    return f"outbox:{path}"


async def send_invitation_email(
    settings: Settings,
    *,
    to_email: str,
    subject: str,
    html_body: str,
) -> str:
    """Returns delivery channel: smtp | outbox:path (SMTP failures fall back to outbox)."""
    if not settings.SMTP_HOST or not settings.SMTP_INVITATIONS_ENABLED:
        return _write_outbox(settings, to_email=to_email, html_body=html_body)

    message = EmailMessage()
    message["From"] = settings.SMTP_FROM
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content("View this invitation in HTML-capable email client.")
    message.add_alternative(html_body, subtype="html")

    use_implicit_tls = settings.SMTP_PORT == 465
    try:
        await aiosmtplib.send(
            message,
            hostname=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USER or None,
            password=settings.SMTP_PASSWORD or None,
            start_tls=not use_implicit_tls,
            use_tls=use_implicit_tls,
            timeout=5,
        )
        return "smtp"
    except Exception as exc:
        logger.warning("SMTP invitation send failed for %s: %s", to_email, exc)
        try:
            return _write_outbox(settings, to_email=to_email, html_body=html_body)
        except OSError as outbox_exc:
            logger.warning("Invitation outbox write failed for %s: %s", to_email, outbox_exc)
            return "outbox:unavailable"
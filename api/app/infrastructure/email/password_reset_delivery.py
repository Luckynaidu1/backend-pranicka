from __future__ import annotations

import logging

from app.core.config import Settings
from app.infrastructure.email.emailjs_sender import send_invitation_emailjs
from app.infrastructure.email.sender import send_invitation_email

logger = logging.getLogger(__name__)


async def deliver_password_reset_email(
    settings: Settings,
    *,
    to_email: str,
    reset_url: str,
    display_name: str = "",
) -> str:
    """SMTP, then EmailJS (same stack as invitations), then outbox."""
    recipient = to_email.strip().lower()
    subject = "Reset your password"
    html_body = f"""
    <p>Hello{(' ' + display_name) if display_name else ''},</p>
    <p>You requested a password reset for your hotel account ({recipient}).</p>
    <p><a href="{reset_url}">Reset your password</a></p>
    <p>This link expires in 1 hour. If you did not request this, ignore this email.</p>
    <p style="font-size:12px;color:#666">{reset_url}</p>
  """

    if settings.SMTP_HOST and settings.SMTP_INVITATIONS_ENABLED:
        channel = await send_invitation_email(
            settings,
            to_email=recipient,
            subject=subject,
            html_body=html_body,
        )
        if channel == "smtp":
            return "smtp"

    if settings.emailjs_invitations_enabled:
        try:
            await send_invitation_emailjs(
                settings,
                to_email=recipient,
                owner_name=display_name or recipient.split("@")[0],
                organization_name="Hotel account",
                product_label="Hotel",
                role_label="Password reset",
                accept_url=reset_url,
                token="",
                expires_label="1 hour",
            )
            return "emailjs"
        except Exception as exc:
            logger.warning("EmailJS password reset failed for %s: %s", recipient, exc)

    return await send_invitation_email(
        settings,
        to_email=recipient,
        subject=subject,
        html_body=html_body,
    )
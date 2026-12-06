from __future__ import annotations

import logging

from app.core.config import Settings
from app.infrastructure.email.emailjs_sender import send_invitation_emailjs
from app.infrastructure.email.sender import send_invitation_email

logger = logging.getLogger(__name__)


async def deliver_invitation_email(
    settings: Settings,
    *,
    to_email: str,
    owner_name: str,
    organization_name: str,
    product_label: str,
    role_label: str,
    accept_url: str,
    token: str,
    expires_label: str,
    subject: str,
    html_body: str,
) -> tuple[str, str | None]:
    """Returns (delivery channel, optional error when a provider failed and fell back)."""
    errors: list[str] = []

    # SMTP sets the real To: header — reliable when EmailJS template/server API is misconfigured.
    if settings.SMTP_HOST and settings.SMTP_INVITATIONS_ENABLED:
        channel = await send_invitation_email(
            settings,
            to_email=to_email,
            subject=subject,
            html_body=html_body,
        )
        if channel == "smtp":
            return "smtp", None
        errors.append("SMTP send failed")

    if settings.emailjs_invitations_enabled:
        try:
            await send_invitation_emailjs(
                settings,
                to_email=to_email,
                owner_name=owner_name,
                organization_name=organization_name,
                product_label=product_label,
                role_label=role_label,
                accept_url=accept_url,
                token=token,
                expires_label=expires_label,
            )
            return "emailjs", None
        except Exception as exc:
            logger.warning("EmailJS failed for %s: %s", to_email, exc)
            detail = str(exc).strip() or exc.__class__.__name__
            errors.append(f"EmailJS failed ({detail})")

    channel = await send_invitation_email(
        settings,
        to_email=to_email,
        subject=subject,
        html_body=html_body,
    )
    return channel, ("; ".join(errors) if errors else None)
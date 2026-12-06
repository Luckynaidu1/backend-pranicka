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
    """Returns (delivery channel, optional error when EmailJS failed and fell back)."""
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
            send_error = str(exc).strip() or exc.__class__.__name__
            fallback = await send_invitation_email(
                settings,
                to_email=to_email,
                subject=subject,
                html_body=html_body,
            )
            return fallback, f"EmailJS failed ({send_error})"

    channel = await send_invitation_email(
        settings,
        to_email=to_email,
        subject=subject,
        html_body=html_body,
    )
    return channel, None
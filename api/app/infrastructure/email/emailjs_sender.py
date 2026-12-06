from __future__ import annotations

import logging

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)

EMAILJS_SEND_URL = "https://api.emailjs.com/api/v1.0/email/send"


async def send_invitation_emailjs(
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
) -> None:
    if not settings.emailjs_invitations_enabled:
        from app.infrastructure.email.emailjs_config import emailjs_missing_fields

        missing = ", ".join(emailjs_missing_fields(settings))
        raise RuntimeError(f"EmailJS is not fully configured (missing: {missing})")

    message = (
        f"You've been invited to set up {organization_name} on {product_label} "
        f"as {role_label}."
    )
    recipient = to_email.strip().lower()
    template_params = {
        "to_email": recipient,
        "email": recipient,
        "to": recipient,
        "user_email": recipient,
        "recipient_email": recipient,
        "name": owner_name,
        "time": expires_label,
        "token": token,
        "invite_url": accept_url,
        "message": message,
    }
    payload: dict = {
        "service_id": settings.EMAILJS_SERVICE_ID,
        "template_id": settings.EMAILJS_TEMPLATE_ID,
        "user_id": settings.EMAILJS_PUBLIC_KEY,
        "template_params": template_params,
    }
    payload["accessToken"] = settings.EMAILJS_PRIVATE_KEY.strip()

    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.post(EMAILJS_SEND_URL, json=payload)
        body_preview = response.text[:500]
        if response.status_code >= 400:
            logger.warning(
                "EmailJS invitation failed for %s: %s %s",
                to_email,
                response.status_code,
                body_preview,
            )
            response.raise_for_status()
        logger.info("EmailJS invitation accepted for %s: %s", to_email, body_preview or response.status_code)
from __future__ import annotations

from app.core.config import Settings


def emailjs_missing_fields(settings: Settings) -> list[str]:
    if not settings.EMAILJS_ENABLED:
        return []
    missing: list[str] = []
    if not settings.EMAILJS_SERVICE_ID.strip():
        missing.append("EMAILJS_SERVICE_ID")
    if not settings.EMAILJS_TEMPLATE_ID.strip():
        missing.append("EMAILJS_TEMPLATE_ID")
    if not settings.EMAILJS_PUBLIC_KEY.strip():
        missing.append("EMAILJS_PUBLIC_KEY")
    if not settings.EMAILJS_PRIVATE_KEY.strip():
        missing.append("EMAILJS_PRIVATE_KEY")
    return missing


def emailjs_invitations_ready(settings: Settings) -> bool:
    return settings.EMAILJS_ENABLED and not emailjs_missing_fields(settings)


def invitation_email_provider(settings: Settings) -> str:
    if emailjs_invitations_ready(settings):
        return "emailjs"
    if settings.SMTP_INVITATIONS_ENABLED and settings.SMTP_HOST.strip():
        return "smtp"
    return "outbox"
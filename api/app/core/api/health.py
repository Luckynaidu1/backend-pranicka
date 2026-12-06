from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.infrastructure.email.emailjs_config import (
    emailjs_invitations_ready,
    emailjs_missing_fields,
    invitation_email_provider,
)

router = APIRouter(tags=["health"])


def _redis_ok(redis_url: str) -> bool:
    if not redis_url.strip():
        return False
    try:
        import redis

        client = redis.from_url(redis_url, socket_connect_timeout=0.5)
        return client.ping()
    except Exception:
        return False


def _postgres_ok(db: Session) -> bool:
    try:
        db.execute(text("select 1"))
        return True
    except Exception:
        return False


@router.get("/health")
def health(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    postgres = _postgres_ok(db)
    emailjs_ready = emailjs_invitations_ready(settings)
    return {
        "status": "ok" if postgres else "degraded",
        "postgres": postgres,
        "redis": _redis_ok(settings.REDIS_URL),
        "invitation_email_provider": invitation_email_provider(settings),
        "emailjs_invitations_ready": emailjs_ready,
        "emailjs_config_missing": (
            emailjs_missing_fields(settings)
            if settings.EMAILJS_ENABLED and not emailjs_ready
            else []
        ),
    }


@router.get("/ready")
def ready(response: Response, db: Session = Depends(get_db)) -> dict:
    postgres = _postgres_ok(db)
    if not postgres:
        response.status_code = 503
        return {"status": "unavailable", "postgres": False}
    return {"status": "ready", "postgres": True}
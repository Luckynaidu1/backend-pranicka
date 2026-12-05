from __future__ import annotations

from typing import Optional, Tuple

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.admin import AdminPortalSession


def _hash_session_token(token: str, pepper: str) -> str:
    return hmac.new(pepper.encode("utf-8"), token.encode("utf-8"), hashlib.sha256).hexdigest()


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def credentials_valid(username: str, password: str, settings: Settings) -> bool:
    return (
        username.strip().lower() == settings.ADMIN_PORTAL_USERNAME.strip().lower()
        and hmac.compare_digest(password, settings.ADMIN_PORTAL_PASSWORD)
    )


def create_portal_session(
    db: Session,
    settings: Settings,
    *,
    username: str,
    display_name: Optional[str] = None,
) -> Tuple[str, AdminPortalSession]:
    token = new_session_token()
    token_hash = _hash_session_token(token, settings.INVITATION_TOKEN_PEPPER)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.ADMIN_SESSION_TTL_HOURS)
    row = AdminPortalSession(
        token_hash=token_hash,
        username=username.strip(),
        display_name=display_name or settings.ADMIN_PORTAL_DISPLAY_NAME,
        expires_at=expires_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return token, row


def get_active_session_by_token(
    db: Session,
    token: str,
    settings: Settings,
) -> Optional[AdminPortalSession]:
    token_hash = _hash_session_token(token, settings.INVITATION_TOKEN_PEPPER)
    stmt = select(AdminPortalSession).where(AdminPortalSession.token_hash == token_hash)
    row = db.scalars(stmt).first()
    if not row or row.revoked_at is not None:
        return None
    if row.expires_at < datetime.now(timezone.utc):
        row.revoked_at = datetime.now(timezone.utc)
        db.commit()
        return None
    return row


def revoke_session(db: Session, row: AdminPortalSession) -> None:
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        db.commit()
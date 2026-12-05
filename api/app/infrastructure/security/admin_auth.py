from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Literal, Optional, Union

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models.admin import AdminPortalSession
from app.core.database import get_db
from app.platform.administration.portal_session import get_active_session_by_token

admin_key_header = APIKeyHeader(name="X-Admin-Api-Key", auto_error=False)
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AdminApiKeyAuth:
    kind: Literal["api_key"] = "api_key"


@dataclass
class AdminBearerAuth:
    kind: Literal["bearer"] = "bearer"
    username: str = ""
    display_name: str = ""


AdminAuthContext = Union[AdminApiKeyAuth, AdminBearerAuth]


def require_admin_api_key(
    api_key: Optional[str] = Security(admin_key_header),
    settings: Settings = Depends(get_settings),
) -> None:
    expected = settings.ADMIN_API_KEY.encode("utf-8")
    provided = (api_key or "").encode("utf-8")
    if not api_key or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing admin API key",
        )


def require_admin_access(
    api_key: Optional[str] = Security(admin_key_header),
    bearer: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminAuthContext:
    if api_key:
        expected = settings.ADMIN_API_KEY.encode("utf-8")
        provided = api_key.encode("utf-8")
        if hmac.compare_digest(provided, expected):
            return AdminApiKeyAuth()

    if bearer and bearer.scheme.lower() == "bearer" and bearer.credentials:
        session = get_active_session_by_token(db, bearer.credentials, settings)
        if session:
            return AdminBearerAuth(username=session.username, display_name=session.display_name)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing admin credentials",
    )


def require_bearer_session(
    bearer: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminPortalSession:
    if not bearer or bearer.scheme.lower() != "bearer" or not bearer.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer session token required",
        )
    session = get_active_session_by_token(db, bearer.credentials, settings)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid",
        )
    return session


def hash_invitation_token(token: str, pepper: str) -> str:
    digest = hmac.new(pepper.encode("utf-8"), token.encode("utf-8"), hashlib.sha256).hexdigest()
    return digest


def new_invitation_token() -> str:
    return secrets.token_urlsafe(32)
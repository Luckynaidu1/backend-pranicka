from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

import jwt
from fastapi import HTTPException, Request
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.crypto.payload_encryption import maybe_attach_payload_key
from app.db.models.identity import Organization, PlatformUser, RefreshSession
from app.platform.identity.auth.schemas import LoginRequest, RegisterRequest
from app.infrastructure.security.passwords import hash_password, verify_password

REFRESH_COOKIE = "platform_refresh"
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15


class AuthConflictError(Exception):
    pass


class AuthAmbiguousLoginError(Exception):
    pass


def refresh_cookie_name() -> str:
    return REFRESH_COOKIE


def hash_refresh_token(raw: str, pepper: str) -> str:
    return hashlib.sha256(f"{pepper}:{raw}".encode()).hexdigest()


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def sign_access_token(
    settings: Settings,
    *,
    sub: str,
    org: str,
    role: str,
    product: str,
    ttl_seconds: Optional[int] = None,
    extra_claims: Optional[dict[str, Any]] = None,
) -> str:
    now = datetime.now(timezone.utc)
    ttl = ttl_seconds if ttl_seconds is not None else settings.JWT_ACCESS_TTL_SECONDS
    payload: dict[str, Any] = {
        "sub": sub,
        "org": org,
        "role": role,
        "product": product,
        "iss": "platform-api",
        "aud": product,
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
    }
    if extra_claims:
        for key, value in extra_claims.items():
            if key not in payload:
                payload[key] = value
    return jwt.encode(payload, settings.JWT_ACCESS_SECRET, algorithm="HS256")


def register_user(db: Session, settings: Settings, body: RegisterRequest) -> PlatformUser:
    email = body.email.lower()
    password_hash = hash_password(body.password, settings)
    try:
        org = Organization(
            id=uuid.uuid4(),
            name=body.organizationName,
            primary_product=body.product,
        )
        db.add(org)
        db.flush()
        user = PlatformUser(
            id=uuid.uuid4(),
            organization_id=org.id,
            email=email,
            password_hash=password_hash,
            role=body.role or "org_admin",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError as exc:
        db.rollback()
        raise AuthConflictError("Email already registered for this organization") from exc


def login_user(
    db: Session,
    settings: Settings,
    body: LoginRequest,
    request: Request,
) -> dict[str, Any]:
    email = body.email.lower()
    now = datetime.now(timezone.utc)

    stmt = (
        select(PlatformUser, Organization)
        .join(Organization, PlatformUser.organization_id == Organization.id)
        .where(
            and_(
                func.lower(PlatformUser.email) == email,
                Organization.primary_product == body.product,
            )
        )
    )
    if body.organizationName:
        stmt = stmt.where(func.lower(Organization.name) == body.organizationName.lower())

    rows = db.execute(stmt).all()
    if not rows:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if len(rows) > 1 and not body.organizationName:
        raise AuthAmbiguousLoginError(
            "Multiple accounts use this email for this product. Sign in with organizationName.",
        )
    if len(rows) > 1:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    user, _org = rows[0]
    if user.locked_until and user.locked_until > now:
        raise HTTPException(status_code=429, detail="Account temporarily locked")

    if not verify_password(body.password, user.password_hash, settings):
        failed = user.failed_login_count + 1
        user.failed_login_count = failed
        user.locked_until = (
            now + timedelta(minutes=LOCKOUT_MINUTES) if failed >= MAX_FAILED_LOGINS else None
        )
        user.updated_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid credentials")

    user.failed_login_count = 0
    user.locked_until = None
    user.updated_at = now

    refresh_raw = generate_refresh_token()
    expires_at = now + timedelta(seconds=settings.JWT_REFRESH_TTL_SECONDS)
    session = RefreshSession(
        id=uuid.uuid4(),
        user_id=user.id,
        product=body.product,
        token_hash=hash_refresh_token(refresh_raw, settings.TOKEN_PEPPER),
        expires_at=expires_at,
        user_agent=(request.headers.get("user-agent") or "")[:512] or None,
        ip_address=request.client.host if request.client else None,
    )
    db.add(session)
    db.commit()

    access = sign_access_token(
        settings,
        sub=str(user.id),
        org=str(user.organization_id),
        role=user.role,
        product=body.product,
    )
    return maybe_attach_payload_key(
        settings,
        {
            "accessToken": access,
            "refreshToken": refresh_raw,
            "expiresIn": settings.JWT_ACCESS_TTL_SECONDS,
            "user": {
                "id": str(user.id),
                "email": user.email,
                "role": user.role,
                "organizationId": str(user.organization_id),
            },
        },
        sub=str(user.id),
        org=str(user.organization_id),
        product=body.product,
    )


def provision_and_login(
    db: Session,
    settings: Settings,
    *,
    email: str,
    password: str,
    organization_name: str,
    product: str,
    role: Literal["org_admin", "operator", "viewer"] = "org_admin",
) -> dict[str, Any]:
    """Invitation accept: register if needed, then return tokens."""
    login_body = LoginRequest(
        email=email,
        password=password,
        product=product,  # type: ignore[arg-type]
        organizationName=organization_name,
    )
    try:
        class DummyReq:
            headers: dict = {}
            client = None

        return login_user(db, settings, login_body, DummyReq())  # type: ignore[arg-type]
    except HTTPException:
        reg = RegisterRequest(
            email=email,
            password=password,
            product=product,  # type: ignore[arg-type]
            organizationName=organization_name,
            role=role,
        )
        try:
            register_user(db, settings, reg)
        except AuthConflictError:
            pass
        return login_user(db, settings, login_body, DummyReq())  # type: ignore[arg-type]


def rotate_refresh_token(
    db: Session,
    settings: Settings,
    raw_refresh: str,
    request: Request,
    product: str,
) -> dict[str, Any]:
    token_hash = hash_refresh_token(raw_refresh, settings.TOKEN_PEPPER)
    now = datetime.now(timezone.utc)

    session = (
        db.query(RefreshSession)
        .filter(
            RefreshSession.token_hash == token_hash,
            RefreshSession.product == product,
            RefreshSession.revoked_at.is_(None),
            RefreshSession.expires_at > now,
        )
        .with_for_update()
        .first()
    )
    if not session:
        raise HTTPException(status_code=401, detail="Invalid refresh session")

    user = db.get(PlatformUser, session.user_id)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid refresh session")

    new_refresh = generate_refresh_token()
    expires_at = now + timedelta(seconds=settings.JWT_REFRESH_TTL_SECONDS)
    client = request.client
    replacement = RefreshSession(
        user_id=user.id,
        product=product,
        token_hash=hash_refresh_token(new_refresh, settings.TOKEN_PEPPER),
        expires_at=expires_at,
        user_agent=(request.headers.get("user-agent") or "")[:512] or None,
        ip_address=client.host if client else None,
    )
    db.add(replacement)
    db.flush()
    session.revoked_at = now
    session.replaced_by_session_id = replacement.id
    db.commit()

    access = sign_access_token(
        settings,
        sub=str(user.id),
        org=str(user.organization_id),
        role=user.role,
        product=product,
    )
    return maybe_attach_payload_key(
        settings,
        {"accessToken": access, "refreshToken": new_refresh, "userId": str(user.id)},
        sub=str(user.id),
        org=str(user.organization_id),
        product=product,
    )


def revoke_refresh_token(db: Session, settings: Settings, raw_refresh: str, product: str) -> None:
    token_hash = hash_refresh_token(raw_refresh, settings.TOKEN_PEPPER)
    now = datetime.now(timezone.utc)
    db.query(RefreshSession).filter(
        RefreshSession.token_hash == token_hash,
        RefreshSession.product == product,
    ).update({"revoked_at": now})
    db.commit()
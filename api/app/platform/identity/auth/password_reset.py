from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from sqlalchemy import and_, func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.admin import TenantPortalUser
from app.db.models.hotel import HotelEmployee
from app.db.models.identity import Organization, PlatformUser, RefreshSession
from app.infrastructure.email.password_reset_delivery import deliver_password_reset_email
from app.infrastructure.security.passwords import hash_password
from app.platform.identity.auth.app_origin import resolve_app_origin

logger = logging.getLogger(__name__)

RESET_PURPOSE = "password_reset"
RESET_TTL_SECONDS = 3600


def _reset_secret(settings: Settings) -> str:
    return f"{settings.JWT_ACCESS_SECRET}:password-reset"


def sign_password_reset_token(
    settings: Settings,
    *,
    email: str,
    product: str,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "purpose": RESET_PURPOSE,
        "email": email.lower(),
        "product": product,
        "iat": now,
        "exp": now + timedelta(seconds=RESET_TTL_SECONDS),
    }
    return jwt.encode(payload, _reset_secret(settings), algorithm="HS256")


def decode_password_reset_token(settings: Settings, token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, _reset_secret(settings), algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise ValueError("Invalid or expired reset link. Request a new one.") from exc
    if payload.get("purpose") != RESET_PURPOSE:
        raise ValueError("Invalid reset link.")
    return payload


def _revoke_platform_sessions(db: Session, user_id: uuid.UUID) -> None:
    now = datetime.now(timezone.utc)
    db.execute(
        update(RefreshSession)
        .where(RefreshSession.user_id == user_id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def _hotel_product_match(product: str) -> bool:
    return product == "hotel"


def _find_reset_profile(db: Session, email: str, product: str) -> tuple[bool, str]:
    """Whether a password exists for this email; display name for the email body."""
    normalized = email.strip().lower()
    if not _hotel_product_match(product):
        row = db.execute(
            select(PlatformUser, Organization)
            .join(Organization, PlatformUser.organization_id == Organization.id)
            .where(
                and_(
                    func.lower(PlatformUser.email) == normalized,
                    Organization.primary_product == product,
                )
            )
            .limit(1)
        ).first()
        if row:
            return True, row[0].email
        return False, ""

    tenant = db.scalars(
        select(TenantPortalUser).where(func.lower(TenantPortalUser.email) == normalized).limit(1)
    ).first()
    if tenant:
        return True, tenant.display_name or tenant.email

    platform_row = db.execute(
        select(PlatformUser)
        .join(Organization, PlatformUser.organization_id == Organization.id)
        .where(
            and_(
                func.lower(PlatformUser.email) == normalized,
                Organization.primary_product == "hotel",
            )
        )
        .limit(1)
    ).first()
    if platform_row:
        return True, platform_row[0].email

    employee = db.scalars(
        select(HotelEmployee)
        .where(
            func.lower(HotelEmployee.email) == normalized,
            HotelEmployee.status == "active",
        )
        .limit(1)
    ).first()
    if employee:
        return True, employee.full_name or employee.email

    return False, ""


def apply_password_to_all_accounts(db: Session, settings: Settings, email: str, new_password: str) -> None:
    """Keep hotel owner, tenant portal, platform JWT, and staff passwords in sync."""
    normalized = email.strip().lower()
    password_hash = hash_password(new_password, settings)
    now = datetime.now(timezone.utc)

    platform_users = list(
        db.scalars(select(PlatformUser).where(func.lower(PlatformUser.email) == normalized))
    )
    for user in platform_users:
        user.password_hash = password_hash
        user.failed_login_count = 0
        user.locked_until = None
        user.updated_at = now
        _revoke_platform_sessions(db, user.id)

    tenant = db.scalars(
        select(TenantPortalUser).where(func.lower(TenantPortalUser.email) == normalized).limit(1)
    ).first()
    if tenant:
        tenant.password_hash = password_hash

    for emp in db.scalars(
        select(HotelEmployee).where(
            func.lower(HotelEmployee.email) == normalized,
            HotelEmployee.status == "active",
        )
    ):
        emp.password_hash = password_hash

    has_employee = db.scalars(
        select(HotelEmployee.id).where(func.lower(HotelEmployee.email) == normalized).limit(1)
    ).first()
    if not platform_users and not tenant and not has_employee:
        raise ValueError("Invalid or expired reset link. Request a new one.")

    db.commit()


async def request_password_reset(
    db: Session,
    settings: Settings,
    *,
    email: str,
    product: str,
    app_origin: str | None = None,
) -> dict[str, Any]:
    normalized = email.strip().lower()
    generic = {
        "ok": True,
        "message": f"If an account exists for {normalized}, password reset instructions were sent to that email.",
    }
    found, display_name = _find_reset_profile(db, normalized, product)
    if not found:
        return generic

    raw_token = sign_password_reset_token(settings, email=normalized, product=product)
    app_base = resolve_app_origin(settings, app_origin=app_origin, product=product)
    reset_url = f"{app_base}/login/reset-password?token={raw_token}"

    channel = await deliver_password_reset_email(
        settings,
        to_email=normalized,
        reset_url=reset_url,
        display_name=display_name,
    )
    logger.info("Password reset email to %s via %s", normalized, channel)

    out = dict(generic)
    if settings.expose_password_reset_link_in_response():
        out["resetUrl"] = reset_url
        out["devResetUrl"] = reset_url
    elif channel.startswith("outbox"):
        out["devResetUrl"] = reset_url
    return out


def apply_password_reset(
    db: Session,
    settings: Settings,
    *,
    token: str,
    new_password: str,
) -> None:
    payload = decode_password_reset_token(settings, token)
    email = str(payload.get("email") or "").lower()
    if not email:
        raise ValueError("Invalid reset link.")
    apply_password_to_all_accounts(db, settings, email, new_password)
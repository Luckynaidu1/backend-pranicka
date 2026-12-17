from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.admin import TenantPortalUser
from app.db.models.hotel import HotelEmployee
from app.db.models.identity import PlatformUser
from app.platform.administration.hotel_users.schemas import HotelUserAccountKind, HotelUserLookupResponse
from app.platform.identity.auth.password_reset import apply_password_to_all_accounts


def lookup_hotel_user_by_email(db: Session, email: str) -> HotelUserLookupResponse:
    normalized = email.strip().lower()
    kinds: list[HotelUserAccountKind] = []
    display_name: str | None = None

    tenant = db.scalars(
        select(TenantPortalUser).where(func.lower(TenantPortalUser.email) == normalized).limit(1)
    ).first()
    if tenant:
        kinds.append("tenant_portal")
        display_name = tenant.display_name or tenant.email

    platform_users = list(
        db.scalars(select(PlatformUser).where(func.lower(PlatformUser.email) == normalized).limit(5))
    )
    if platform_users:
        kinds.append("platform_user")
        if not display_name:
            display_name = platform_users[0].email

    employees = list(
        db.scalars(
            select(HotelEmployee).where(
                func.lower(HotelEmployee.email) == normalized,
                HotelEmployee.status == "active",
            ).limit(5)
        )
    )
    if employees:
        kinds.append("hotel_employee")
        if not display_name:
            display_name = employees[0].full_name or employees[0].email

    return HotelUserLookupResponse(
        found=bool(kinds),
        email=normalized,
        displayName=display_name,
        accountKinds=kinds,
    )


def admin_set_hotel_user_password(
    db: Session,
    settings: Settings,
    *,
    email: str,
    new_password: str,
) -> str:
    normalized = email.strip().lower()
    if len(new_password) < 12:
        raise ValueError("Password must be at least 12 characters.")

    profile = lookup_hotel_user_by_email(db, normalized)
    if not profile.found:
        raise ValueError("No hotel or portal account found for that email.")

    try:
        apply_password_to_all_accounts(db, settings, normalized, new_password)
    except ValueError as exc:
        msg = str(exc)
        if "Invalid or expired reset link" in msg:
            raise ValueError("No hotel or portal account found for that email.") from exc
        raise

    return normalized
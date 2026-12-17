from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from sqlalchemy import select

from app.db.models.admin import AdminPortalSession, TenantPortalUser
from app.core.database import get_db
from app.db.models.admin import Account
from app.platform.administration.portal_auth_schemas import (
    AdminLoginRequest,
    AdminLoginResponse,
    AdminLogoutResponse,
    AdminSessionOut,
    PlatformProductLoginResponse,
    PlatformProductUserOut,
    TenantLoginRequest,
    TenantProductLoginRequest,
)
from app.infrastructure.security.admin_auth import require_bearer_session
from app.platform.administration.portal_session import create_portal_session, credentials_valid, revoke_session
from app.infrastructure.security.passwords import verify_password_with_upgrade
from app.platform.identity.auth.router import set_refresh_cookie
from app.platform.identity.sync import (
    PlatformSyncError,
    product_slug_for_tenant,
    provision_and_login_platform_user,
)
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=AdminLoginResponse)
def admin_login(
    body: AdminLoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminLoginResponse:
    if not credentials_valid(body.username, body.password, settings):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    token, row = create_portal_session(db, settings, username=body.username)
    return AdminLoginResponse(
        access_token=token,
        username=row.username,
        display_name=row.display_name,
        expires_at=row.expires_at,
    )


@router.get("/me", response_model=AdminSessionOut)
def admin_session_me(
    session: AdminPortalSession = Depends(require_bearer_session),
) -> AdminSessionOut:
    active = session.revoked_at is None and session.expires_at > datetime.now(timezone.utc)
    return AdminSessionOut(
        username=session.username,
        display_name=session.display_name,
        expires_at=session.expires_at,
        active=active,
    )


@router.post("/tenant-login", response_model=AdminLoginResponse)
def tenant_login(
    body: TenantLoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminLoginResponse:
    stmt = select(TenantPortalUser).where(TenantPortalUser.email == body.email.lower())
    user = db.scalars(stmt).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    ok, upgraded_hash = verify_password_with_upgrade(body.password, user.password_hash, settings)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if upgraded_hash:
        user.password_hash = upgraded_hash
        db.commit()
    token, row = create_portal_session(
        db,
        settings,
        username=user.email,
        display_name=user.display_name,
    )
    return AdminLoginResponse(
        access_token=token,
        username=row.username,
        display_name=row.display_name,
        expires_at=row.expires_at,
    )


@router.post("/tenant-product-login", response_model=PlatformProductLoginResponse)
def tenant_product_login(
    body: TenantProductLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PlatformProductLoginResponse:
    """Verify Lucky tenant credentials, ensure platform-api user exists, return platform JWT."""
    stmt = select(TenantPortalUser).where(TenantPortalUser.email == body.email.lower())
    user = db.scalars(stmt).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    ok, upgraded_hash = verify_password_with_upgrade(body.password, user.password_hash, settings)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if upgraded_hash:
        user.password_hash = upgraded_hash
        db.commit()
    company = db.get(Account, user.company_account_id)
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant account is missing organization data",
        )
    product = product_slug_for_tenant(user, company)
    if product == "hotel-stays":
        product = "hotel"
    if len(body.password) < 12:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 12 characters for hotel API access. Reset it from the admin invitation flow.",
        )
    try:
        platform_auth = provision_and_login_platform_user(
            settings,
            db,
            email=user.email,
            password=body.password,
            organization_name=company.organization_name,
            product=product,
            role=user.role.value,  # type: ignore[arg-type]
        )
    except PlatformSyncError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    if product == "hotel" and (refresh_token := platform_auth.get("refreshToken")):
        set_refresh_cookie(response, settings, refresh_token)
    platform_user = platform_auth.get("user") or {}
    return PlatformProductLoginResponse(
        accessToken=str(platform_auth["accessToken"]),
        expiresIn=int(platform_auth.get("expiresIn", 3600)),
        user=PlatformProductUserOut(
            id=str(platform_user.get("id", "")),
            email=str(platform_user.get("email", user.email)),
            role=str(platform_user.get("role", user.role.value)),
            organizationId=str(platform_user.get("organizationId", "")),
        ),
    )


@router.post("/logout", response_model=AdminLogoutResponse)
def admin_logout(
    session: AdminPortalSession = Depends(require_bearer_session),
    db: Session = Depends(get_db),
) -> AdminLogoutResponse:
    revoke_session(db, session)
    return AdminLogoutResponse(message="Signed out successfully.")

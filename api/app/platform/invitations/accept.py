from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.platform.administration.domain.enums import AccountProductType, AccountScopeType, InvitationStatus
from app.db.models.admin import Account, Invitation, TenantPortalUser
from app.infrastructure.security.passwords import hash_password
from app.platform.identity.sync import (
    PlatformSyncError,
    product_slug_for_invitation,
    provision_and_login_platform_user,
)


class InvitationAcceptError(Exception):
    """Raised when accept cannot proceed; map to HTTP status in the router."""


class InvitationEmailTakenError(InvitationAcceptError):
    pass


def resolve_segment_slug(inv: Invitation) -> str:
    if inv.segment_slug:
        slug = inv.segment_slug
        if slug == "hotel-stays":
            return "hotel"
        return slug
    return "pg-monitor" if inv.account_type == AccountProductType.pg else "hotel"


def product_app_login_url(settings: Settings, segment_slug: str) -> str:
    base = settings.product_app_url_for_segment(segment_slug)
    return f"{base.rstrip('/')}/login"


def _platform_role(inv: Invitation) -> str:
    return inv.role.value


def _complete_accepted_invitation(
    db: Session,
    settings: Settings,
    inv: Invitation,
    company: Account,
    user: TenantPortalUser,
    *,
    password: str,
) -> tuple[Account, TenantPortalUser, str]:
    user.password_hash = hash_password(password, settings)
    inv.status = InvitationStatus.accepted
    inv.company_account_id = company.id
    login_url = product_app_login_url(settings, resolve_segment_slug(inv))
    try:
        provision_and_login_platform_user(
            settings,
            db,
            email=inv.invitee_email.lower(),
            password=password,
            organization_name=company.organization_name,
            product=product_slug_for_invitation(inv),
            role=_platform_role(inv),  # type: ignore[arg-type]
        )
    except PlatformSyncError as exc:
        db.rollback()
        raise InvitationAcceptError(
            f"Account created in admin portal but product sign-in setup failed: {exc}"
        ) from exc
    db.commit()
    db.refresh(company)
    db.refresh(user)
    return company, user, login_url


def accept_invitation(
    db: Session,
    settings: Settings,
    inv: Invitation,
    *,
    password: str,
) -> tuple[Account, TenantPortalUser, str]:
    email = inv.invitee_email.lower()
    existing_user = db.scalars(select(TenantPortalUser).where(TenantPortalUser.email == email)).first()
    if existing_user is not None:
        company = db.get(Account, existing_user.company_account_id)
        if company is None:
            raise InvitationAcceptError("Portal user exists but company account is missing")
        if company.organization_name.strip().casefold() != inv.organization_name.strip().casefold():
            raise InvitationEmailTakenError(
                "An account with this email already exists for another organization. Sign in instead."
            )
        return _complete_accepted_invitation(db, settings, inv, company, existing_user, password=password)

    segment_slug = resolve_segment_slug(inv)

    company = Account(
        account_scope_type=AccountScopeType.company,
        account_type=inv.account_type,
        organization_name=inv.organization_name,
        owner_name=inv.owner_name,
        owner_email=email,
        owner_phone=inv.owner_phone,
        tax_registered=inv.tax_registered,
        gst_number=inv.gst_number,
        tax_number=inv.tax_number,
        subscription_definition_id=inv.subscription_definition_id,
        segment_slug=segment_slug,
    )
    db.add(company)
    db.flush()

    user = TenantPortalUser(
        company_account_id=company.id,
        email=email,
        password_hash=hash_password(password, settings),
        role=inv.role,
        segment_slug=segment_slug,
        display_name=inv.owner_name,
    )
    db.add(user)
    return _complete_accepted_invitation(db, settings, inv, company, user, password=password)


def accept_invitation_idempotent_response(
    db: Session,
    settings: Settings,
    inv: Invitation,
) -> tuple[Account, str] | None:
    """If the invitation was already accepted, return company + login URL."""
    if inv.status != InvitationStatus.accepted or inv.company_account_id is None:
        return None
    company = db.get(Account, inv.company_account_id)
    if company is None:
        raise InvitationAcceptError("Invitation accepted but organization record is missing")
    login_url = product_app_login_url(settings, resolve_segment_slug(inv))
    return company, login_url
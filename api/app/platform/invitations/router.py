from datetime import datetime, timedelta, timezone
from typing import List
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.platform.administration.domain.enums import InvitationStatus
from app.db.models.admin import Invitation
from app.core.database import get_db
from app.platform.invitations.schemas import (
    InvitationAcceptRequest,
    InvitationAcceptResponse,
    InvitationCreate,
    InvitationMailPreview,
    InvitationOut,
)
from app.platform.invitations.accept import (
    InvitationAcceptError,
    InvitationEmailTakenError,
    accept_invitation,
    accept_invitation_idempotent_response,
)
from app.core.limiter import limiter
from app.infrastructure.security.admin_auth import hash_invitation_token, new_invitation_token, require_admin_access
from app.infrastructure.email.sender import send_invitation_email
from app.platform.invitations.mail import build_invitation_html, build_invitation_subject
from app.platform.invitations.service import InvitationService

router = APIRouter(prefix="/invitations", tags=["invitations"])

PRODUCT_LABEL = {"hotel": "Hotel", "pg": "PG Monitor"}
ROLE_LABEL = {"org_admin": "Organization admin", "operator": "Operator", "viewer": "Viewer"}


def _ensure_pending(inv: Invitation) -> None:
    if inv.status == InvitationStatus.revoked:
        raise HTTPException(status_code=410, detail="Invitation was revoked")
    if inv.status == InvitationStatus.accepted:
        raise HTTPException(status_code=410, detail="Invitation already accepted")
    if inv.expires_at < datetime.now(timezone.utc):
        inv.status = InvitationStatus.expired
        raise HTTPException(status_code=410, detail="Invitation expired")


@router.post(
    "",
    response_model=InvitationOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_access)],
)
async def create_invitation(
    body: InvitationCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvitationOut:
    return await InvitationService(db).create(body, settings)


@router.get(
    "",
    response_model=List[InvitationOut],
    dependencies=[Depends(require_admin_access)],
)
def list_invitations(db: Session = Depends(get_db)) -> List[Invitation]:
    return InvitationService(db).list_invitations()


@router.get(
    "/{invitation_id}",
    response_model=InvitationOut,
    dependencies=[Depends(require_admin_access)],
)
def get_invitation(invitation_id: UUID, db: Session = Depends(get_db)) -> Invitation:
    return InvitationService(db).get(invitation_id)


public_router = APIRouter(prefix="/public/invitations", tags=["invitations-public"])


@public_router.get("/{token}", response_model=InvitationMailPreview)
@limiter.limit("60/minute")
def preview_invitation_by_token(
    request: Request,
    token: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvitationMailPreview:
    """Public endpoint — same HTML the user sees in the invitation email."""
    token_hash = hash_invitation_token(token, settings.INVITATION_TOKEN_PEPPER)
    stmt = select(Invitation).where(Invitation.token_hash == token_hash)
    inv = db.scalars(stmt).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found")
    try:
        _ensure_pending(inv)
    except HTTPException:
        db.commit()
        raise
    return InvitationMailPreview(
        organization_name=inv.organization_name,
        owner_name=inv.owner_name,
        account_type=inv.account_type,
        role=inv.role,
        status=inv.status,
        expires_at=inv.expires_at,
        email_subject=inv.email_subject,
        email_html=inv.email_html,
    )


@public_router.post("/{token}/accept", response_model=InvitationAcceptResponse)
@limiter.limit("20/minute")
async def accept_invitation_by_token(
    request: Request,
    token: str,
    payload: InvitationAcceptRequest = Body(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvitationAcceptResponse:
    token_hash = hash_invitation_token(token, settings.INVITATION_TOKEN_PEPPER)
    stmt = select(Invitation).where(Invitation.token_hash == token_hash).with_for_update()
    inv = db.scalars(stmt).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found")

    from app.platform.invitations.accept import resolve_segment_slug

    idempotent = accept_invitation_idempotent_response(db, settings, inv)
    if idempotent is not None:
        company, login_url = idempotent
        segment = resolve_segment_slug(inv)
        return InvitationAcceptResponse(
            organization_name=company.organization_name,
            segment_slug=segment,
            login_url=f"{login_url}?email={quote(inv.invitee_email)}",
            email=inv.invitee_email,
        )

    try:
        _ensure_pending(inv)
    except HTTPException:
        db.commit()
        raise

    try:
        company, _user, login_url = accept_invitation(db, settings, inv, password=payload.password)
    except InvitationEmailTakenError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InvitationAcceptError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    segment = resolve_segment_slug(inv)
    return InvitationAcceptResponse(
        organization_name=company.organization_name,
        segment_slug=segment,
        login_url=f"{login_url}?email={quote(inv.invitee_email)}",
        email=inv.invitee_email,
    )
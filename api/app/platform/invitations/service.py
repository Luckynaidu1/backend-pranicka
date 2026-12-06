from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import List
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.platform.invitations.schemas import InvitationCreate, InvitationOut
from app.infrastructure.email.invitation_delivery import deliver_invitation_email
from app.platform.invitations.mail import build_invitation_html, build_invitation_subject
from app.infrastructure.security.admin_auth import hash_invitation_token, new_invitation_token
from app.platform.administration.domain.enums import InvitationStatus
from app.db.models.admin import Invitation
from app.platform.invitations.repository import InvitationRepository

PRODUCT_LABEL = {"hotel": "Hotel", "pg": "PG Monitor"}
ROLE_LABEL = {"org_admin": "Organization admin", "operator": "Operator", "viewer": "Viewer"}


class InvitationService:
    def __init__(self, db: Session) -> None:
        self._repo = InvitationRepository(db)
        self._db = db

    async def create(self, body: InvitationCreate, settings: Settings) -> InvitationOut:
        token = new_invitation_token()
        token_hash = hash_invitation_token(token, settings.INVITATION_TOKEN_PEPPER)
        expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.INVITE_TTL_HOURS)
        product_label = PRODUCT_LABEL[body.account_type.value]
        role_label = ROLE_LABEL[body.role.value]
        accept_url = f"{settings.INVITE_PUBLIC_BASE_URL.rstrip('/')}?token={token}"
        expires_label = expires_at.strftime("%d %b %Y, %H:%M UTC")
        subject = build_invitation_subject(
            organization_name=body.organization_name,
            product_label=product_label,
        )
        email_html = build_invitation_html(
            organization_name=body.organization_name,
            owner_name=body.owner_name,
            product_label=product_label,
            role_label=role_label,
            accept_url=accept_url,
            expires_label=expires_label,
        )
        row = Invitation(
            token_hash=token_hash,
            invitee_email=body.email.lower(),
            owner_name=body.owner_name,
            organization_name=body.organization_name,
            owner_phone=body.owner_phone,
            account_type=body.account_type,
            role=body.role,
            segment_slug=body.segment_slug,
            subscription_definition_id=body.subscription_definition_id,
            tax_registered=body.tax_registered,
            gst_number=body.gst_number,
            tax_number=body.tax_number,
            status=InvitationStatus.pending,
            email_subject=subject,
            email_html=email_html,
            expires_at=expires_at,
        )
        row = self._repo.add(row)
        delivery = "client"
        send_error: str | None = None
        if settings.INVITATION_SERVER_EMAIL_ENABLED:
            delivery = "outbox:unavailable"
            try:
                delivery, send_error = await deliver_invitation_email(
                    settings,
                    to_email=row.invitee_email,
                    owner_name=body.owner_name,
                    organization_name=body.organization_name,
                    product_label=product_label,
                    role_label=role_label,
                    accept_url=accept_url,
                    token=token,
                    expires_label=expires_label,
                    subject=subject,
                    html_body=email_html,
                )
            except Exception as exc:
                logging.getLogger(__name__).warning(
                    "Invitation email step failed for %s: %s",
                    row.invitee_email,
                    exc,
                )
                send_error = str(exc).strip() or exc.__class__.__name__
        out = InvitationOut.model_validate(row)
        return out.model_copy(
            update={
                "email_delivery": delivery,
                "email_send_error": send_error,
                "accept_url": accept_url,
                "invitation_token": token,
            }
        )

    def list_invitations(self) -> List[Invitation]:
        return self._repo.list_all()

    def get(self, invitation_id: UUID) -> Invitation:
        row = self._repo.get(invitation_id)
        if not row:
            raise HTTPException(status_code=404, detail="Invitation not found")
        return row

    def get_by_token_hash(self, token_hash: str) -> Invitation:
        row = self._repo.get_by_token_hash(token_hash)
        if not row:
            raise HTTPException(status_code=404, detail="Invitation not found")
        return row
from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.platform.administration.domain.enums import InvitationStatus
from app.db.models.admin import Invitation


class InvitationRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, row: Invitation) -> Invitation:
        self._db.add(row)
        self._db.commit()
        self._db.refresh(row)
        return row

    def get(self, invitation_id: UUID) -> Optional[Invitation]:
        return self._db.get(Invitation, invitation_id)

    def get_by_token_hash(self, token_hash: str) -> Optional[Invitation]:
        stmt = select(Invitation).where(Invitation.token_hash == token_hash).limit(1)
        return self._db.scalars(stmt).first()

    def list_all(self, *, status: Optional[InvitationStatus] = None) -> List[Invitation]:
        stmt = select(Invitation).order_by(Invitation.created_at.desc())
        if status:
            stmt = stmt.where(Invitation.status == status)
        return list(self._db.scalars(stmt).all())

    def save(self, row: Invitation) -> Invitation:
        self._db.commit()
        self._db.refresh(row)
        return row
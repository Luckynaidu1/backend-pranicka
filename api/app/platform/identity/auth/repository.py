from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.db.models.identity import Organization, PlatformUser


class UserRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, user_id: UUID) -> Optional[PlatformUser]:
        return self._db.get(PlatformUser, user_id)

    def find_login_candidates(
        self,
        *,
        email: str,
        product: str,
        organization_name: Optional[str] = None,
    ) -> list[tuple[PlatformUser, Organization]]:
        stmt = (
            select(PlatformUser, Organization)
            .join(Organization, PlatformUser.organization_id == Organization.id)
            .where(
                and_(
                    func.lower(PlatformUser.email) == email.lower(),
                    Organization.primary_product == product,
                )
            )
        )
        if organization_name:
            stmt = stmt.where(func.lower(Organization.name) == organization_name.lower())
        return list(self._db.execute(stmt).all())
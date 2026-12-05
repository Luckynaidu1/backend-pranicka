"""Hotel persistence (org-scoped property access)."""
from __future__ import annotations

import uuid

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models.hotel import HotelProperty


class HotelPropertyRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_for_org(self, organization_id: uuid.UUID, external_id: str) -> HotelProperty | None:
        return self._db.scalars(
            select(HotelProperty).where(
                and_(
                    HotelProperty.organization_id == organization_id,
                    HotelProperty.external_id == external_id,
                )
            )
        ).first()
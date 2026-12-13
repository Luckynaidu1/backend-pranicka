"""Resolve payment scope from JWT + property external id."""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.auth.deps import AuthContext
from app.db.models.hotel import HotelProperty
from app.domains.hotel.services.operations import resolve_property_for_org


def parse_org_uuid(auth: AuthContext) -> uuid.UUID:
    try:
        return uuid.UUID(str(auth.organization_id))
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid organization in token") from exc


def resolve_property_scope(
    db: Session,
    auth: AuthContext,
    property_external_id: str | None,
) -> tuple[uuid.UUID, HotelProperty | None]:
    org_id = parse_org_uuid(auth)
    ext = (property_external_id or auth.hotel_property_id or "").strip()
    if not ext:
        return org_id, None
    prop = resolve_property_for_org(db, str(org_id), ext)
    if auth.hotel_property_id and auth.hotel_property_id != prop.external_id:
        raise HTTPException(status_code=403, detail="Property scope mismatch")
    return org_id, prop
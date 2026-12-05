"""Per-property owner WhatsApp alert numbers (separate table — no ALTER on hotel_properties)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Mapping

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models.hotel import HotelPropertyOwnerNotify

_CREATE_SQL = """
CREATE TABLE IF NOT EXISTS hotel_property_owner_notify (
  property_id uuid PRIMARY KEY
    REFERENCES hotel_properties(id) ON DELETE CASCADE,
  whatsapp_primary varchar(32) NOT NULL DEFAULT '',
  whatsapp_secondary varchar(32) NOT NULL DEFAULT '',
  updated_at timestamptz NOT NULL DEFAULT now()
);
"""

_table_ready = False


def ensure_owner_notify_table(db: Session) -> None:
    global _table_ready
    if _table_ready:
        return
    db.execute(text(_CREATE_SQL))
    db.commit()
    _table_ready = True


def _normalize_phone(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()[:32]


def get_owner_notify_row(db: Session, property_id: uuid.UUID) -> HotelPropertyOwnerNotify | None:
    ensure_owner_notify_table(db)
    return db.scalars(
        select(HotelPropertyOwnerNotify).where(HotelPropertyOwnerNotify.property_id == property_id)
    ).first()


def owner_notify_for_property(db: Session, property_id: uuid.UUID) -> tuple[str, str]:
    row = get_owner_notify_row(db, property_id)
    if not row:
        return "", ""
    return (row.whatsapp_primary or "").strip(), (row.whatsapp_secondary or "").strip()


def owner_notify_by_property_ids(
    db: Session, property_ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[str, str]]:
    if not property_ids:
        return {}
    ensure_owner_notify_table(db)
    rows = db.scalars(
        select(HotelPropertyOwnerNotify).where(HotelPropertyOwnerNotify.property_id.in_(property_ids))
    ).all()
    out = {pid: ("", "") for pid in property_ids}
    for row in rows:
        out[row.property_id] = ((row.whatsapp_primary or "").strip(), (row.whatsapp_secondary or "").strip())
    return out


def upsert_owner_notify(
    db: Session,
    property_id: uuid.UUID,
    *,
    primary: str | None = None,
    secondary: str | None = None,
    body: Mapping[str, Any] | None = None,
) -> tuple[str, str]:
    ensure_owner_notify_table(db)
    row = get_owner_notify_row(db, property_id)
    if row is None:
        row = HotelPropertyOwnerNotify(property_id=property_id)
        db.add(row)
    if body is not None:
        if "ownerNotifyWhatsappPrimary" in body:
            row.whatsapp_primary = _normalize_phone(body.get("ownerNotifyWhatsappPrimary"))
        if "ownerNotifyWhatsappSecondary" in body:
            row.whatsapp_secondary = _normalize_phone(body.get("ownerNotifyWhatsappSecondary"))
    else:
        if primary is not None:
            row.whatsapp_primary = _normalize_phone(primary)
        if secondary is not None:
            row.whatsapp_secondary = _normalize_phone(secondary)
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return (row.whatsapp_primary or "").strip(), (row.whatsapp_secondary or "").strip()
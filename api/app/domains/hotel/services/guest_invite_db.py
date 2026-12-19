"""Postgres persistence for hotel guest invites."""
from __future__ import annotations

import json
import secrets
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models.hotel import HotelGuestInvite, HotelProperty, HotelRoom, HotelRoomCategory
from app.domains.hotel.services.check_in_intake import intake_from_json
from app.domains.hotel.services.guest_invite_offer import invite_offer_api_fields, offer_to_json

_APP_ROOT = Path(__file__).resolve().parents[4]
_LEGACY_INVITES_FILE = _APP_ROOT / "var" / "local" / "hotel-guest-invites.json"
_legacy_import_started = False


def _parse_date(value: str) -> date:
    return date.fromisoformat((value or "").strip()[:10])


def invite_to_api(row: HotelGuestInvite) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "token": row.token,
        "organizationId": str(row.organization_id),
        "propertyExternalId": row.property_external_id,
        "roomId": row.room_external_id,
        "phone": row.phone,
        "checkIn": row.check_in.isoformat(),
        "checkOut": row.check_out.isoformat(),
        "inviteKind": row.invite_kind,
        "status": row.status,
        "createdAt": row.created_at.isoformat() if row.created_at else "",
        "bookingId": row.booking_external_id,
        "guestId": row.guest_external_id,
    }
    if row.status in ("guest_submitted", "completed"):
        intake = intake_from_json(row.intake_json)
        if intake:
            payload["intake"] = intake
    payload.update(invite_offer_api_fields(row))
    return payload


def ensure_legacy_invite_import(db: Session) -> None:
    global _legacy_import_started
    if _legacy_import_started:
        return
    _legacy_import_started = True
    count = db.scalar(select(func.count()).select_from(HotelGuestInvite)) or 0
    if count > 0 or not _LEGACY_INVITES_FILE.is_file():
        return
    try:
        parsed = json.loads(_LEGACY_INVITES_FILE.read_text(encoding="utf-8"))
        if not isinstance(parsed, list):
            return
        for row in parsed:
            if not isinstance(row, dict) or not row.get("token"):
                continue
            try:
                org_id = uuid.UUID(str(row.get("organizationId")))
            except (ValueError, TypeError):
                continue
            prop_ext = str(row.get("propertyExternalId") or "")
            prop = db.scalars(
                select(HotelProperty).where(
                    HotelProperty.organization_id == org_id,
                    HotelProperty.external_id == prop_ext,
                ).limit(1)
            ).first()
            if not prop and prop_ext:
                prop = db.scalars(
                    select(HotelProperty).where(HotelProperty.organization_id == org_id).limit(1)
                ).first()
            if not prop:
                continue
            token = str(row["token"])
            if db.get(HotelGuestInvite, token):
                continue
            db.add(
                HotelGuestInvite(
                    token=token,
                    organization_id=org_id,
                    property_id=prop.id,
                    property_external_id=prop.external_id,
                    room_external_id=str(row.get("roomId") or ""),
                    phone=str(row.get("phone") or ""),
                    check_in=_parse_date(str(row.get("checkIn") or "2000-01-01")),
                    check_out=_parse_date(str(row.get("checkOut") or "2000-01-02")),
                    invite_kind=str(row.get("inviteKind") or "check_in"),
                    status=str(row.get("status") or "awaiting_guest"),
                    booking_external_id=row.get("bookingId"),
                    created_at=datetime.now(timezone.utc),
                )
            )
        db.commit()
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        db.rollback()


def find_property_and_room(
    db: Session, organization_id: uuid.UUID, room_external_id: str
) -> Optional[tuple[HotelProperty, HotelRoom]]:
    room = db.scalar(
        select(HotelRoom)
        .join(HotelProperty, HotelRoom.property_id == HotelProperty.id)
        .where(
            HotelProperty.organization_id == organization_id,
            HotelRoom.external_id == room_external_id,
        )
        .limit(1)
    )
    if not room:
        return None
    prop = db.get(HotelProperty, room.property_id)
    if not prop:
        return None
    return prop, room


def create_invite(
    db: Session,
    organization_id: uuid.UUID,
    *,
    property_row: HotelProperty,
    room_external_id: str,
    phone: str,
    check_in: str,
    check_out: str,
    invite_kind: str,
    token: Optional[str],
    offer_json: Optional[str] = None,
) -> dict[str, Any]:
    ensure_legacy_invite_import(db)
    token_value = (token or "").strip() or secrets.token_hex(16)
    check_in_d = _parse_date(check_in)
    check_out_d = _parse_date(check_out)

    existing = db.get(HotelGuestInvite, token_value)
    if existing and existing.status != "cancelled":
        if (
            existing.organization_id == organization_id
            and existing.property_id == property_row.id
            and existing.room_external_id == room_external_id
            and existing.check_in == check_in_d
            and existing.check_out == check_out_d
        ):
            if offer_json is not None:
                existing.offer_json = offer_json or None
                db.commit()
                db.refresh(existing)
            return invite_to_api(existing)
        token_value = secrets.token_hex(16)

    for _ in range(4):
        row = HotelGuestInvite(
            token=token_value,
            organization_id=organization_id,
            property_id=property_row.id,
            property_external_id=property_row.external_id,
            room_external_id=room_external_id,
            phone=phone.strip(),
            check_in=check_in_d,
            check_out=check_out_d,
            invite_kind=invite_kind or "check_in",
            status="awaiting_guest",
            offer_json=offer_json or None,
        )
        db.add(row)
        try:
            db.commit()
            db.refresh(row)
            return invite_to_api(row)
        except IntegrityError:
            db.rollback()
            token_value = secrets.token_hex(16)

    raise RuntimeError("Could not allocate a unique guest invite token")


def get_invite(db: Session, token: str) -> Optional[HotelGuestInvite]:
    ensure_legacy_invite_import(db)
    row = db.get(HotelGuestInvite, token.strip())
    if not row or row.status == "cancelled":
        return None
    return row


def complete_invite(db: Session, invite: HotelGuestInvite, booking_external_id: str) -> None:
    invite.status = "completed"
    invite.booking_external_id = booking_external_id
    db.commit()


def public_invite_payload(db: Session, invite: HotelGuestInvite) -> dict[str, Any]:
    located = find_property_and_room(db, invite.organization_id, invite.room_external_id)
    if not located:
        return {"invite": invite_to_api(invite), "room": None, "property": None, "categoryName": None}

    from app.domains.hotel.services.room_pricing import pricing_rules_for_api, split_facilities_and_pricing

    prop, room = located
    category_name: Optional[str] = None
    category_external: Optional[str] = None
    if room.category_id:
        cat = db.get(HotelRoomCategory, room.category_id)
        category_name = cat.name if cat else None
        category_external = cat.external_id if cat else None

    amenities, pricing, _meta = split_facilities_and_pricing(room.facilities)

    return {
        "invite": invite_to_api(invite),
        "property": {"id": prop.external_id, "name": prop.name},
        "room": {
            "id": room.external_id,
            "hotelId": prop.external_id,
            "number": room.number,
            "floor": room.floor,
            "basePrice": float(room.base_price),
            "categoryId": category_external,
            "categoryName": category_name,
            "facilities": amenities,
            "pricingRules": pricing_rules_for_api(pricing),
            "status": room.status,
        },
        "categoryName": category_name,
    }
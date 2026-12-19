"""Persist and query hotel PMS staff activity (who did what)."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

from sqlalchemy import select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.auth.deps import AuthContext
from app.db.models.hotel import HotelActivityLog, HotelEmployee, HotelProperty
from app.db.models.identity import PlatformUser

logger = logging.getLogger(__name__)

_ACTION_LABELS: dict[str, str] = {
    "room.create": "Room added",
    "room.update": "Room updated",
    "room.delete": "Room removed",
    "booking.create": "Booking created",
    "booking.update": "Booking updated",
    "booking.check_in": "Checked in",
    "booking.check_out": "Checked out",
    "booking.extend": "Stay extended",
    "booking.cancel": "Booking cancelled",
    "guest.upsert": "Guest profile saved",
    "guest_invite.create": "Guest link sent",
    "reception.check_in": "Reception check-in",
    "payment.create": "Payment recorded",
    "reservation.create": "Reservation created",
}


def resolve_actor(db: Session, auth: AuthContext) -> tuple[str, str]:
    role = str(auth.role or "")
    if auth.principal == "hotel_employee":
        try:
            uid = uuid.UUID(auth.user_id)
        except ValueError:
            return "Staff", role
        emp = db.get(HotelEmployee, uid)
        if emp and emp.full_name:
            return emp.full_name.strip(), role
        if emp and emp.username:
            return emp.username, role
        return "Staff", role
    try:
        uid = uuid.UUID(auth.user_id)
    except ValueError:
        return "User", role
    user = db.get(PlatformUser, uid)
    if user and user.email:
        return user.email, role
    return "User", role


def write_hotel_activity(
    db: Session,
    *,
    auth: AuthContext,
    property_row: HotelProperty,
    action: str,
    summary: str,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    details: Optional[Mapping[str, Any]] = None,
) -> None:
    try:
        actor_name, actor_role = resolve_actor(db, auth)
        row = HotelActivityLog(
            organization_id=property_row.organization_id,
            property_id=property_row.id,
            actor_user_id=str(auth.user_id),
            actor_name=actor_name[:160],
            actor_role=(actor_role or "")[:64],
            action=action[:64],
            summary=summary.strip()[:4000],
            entity_type=(entity_type or None),
            entity_id=(str(entity_id)[:64] if entity_id else None),
            details=dict(details or {}),
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("hotel activity log write failed action=%s", action)


def list_hotel_activity_logs(
    db: Session,
    property_row: HotelProperty,
    *,
    limit: int = 100,
    before: Optional[datetime] = None,
) -> list[dict[str, Any]]:
    lim = max(1, min(int(limit), 200))
    stmt = (
        select(HotelActivityLog)
        .where(HotelActivityLog.property_id == property_row.id)
        .order_by(HotelActivityLog.created_at.desc())
        .limit(lim)
    )
    if before is not None:
        stmt = stmt.where(HotelActivityLog.created_at < before)
    try:
        rows = db.scalars(stmt).all()
    except ProgrammingError as exc:
        db.rollback()
        msg = str(getattr(exc, "orig", exc))
        if "hotel_activity_logs" in msg and "does not exist" in msg:
            logger.error(
                "hotel_activity_logs table missing — run: alembic upgrade d1e2f3a4b7c8"
            )
            return []
        raise
    return [_map_row(r) for r in rows]


def _map_row(row: HotelActivityLog) -> dict[str, Any]:
    created = row.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return {
        "id": str(row.id),
        "actorName": row.actor_name,
        "actorRole": row.actor_role,
        "action": row.action,
        "actionLabel": _ACTION_LABELS.get(row.action, row.action.replace("_", " ").replace(".", " — ").title()),
        "summary": row.summary,
        "entityType": row.entity_type,
        "entityId": row.entity_id,
        "details": row.details if isinstance(row.details, dict) else {},
        "createdAt": created.isoformat(),
    }


def _money_inr(val: Any) -> str:
    try:
        n = float(val)
        if n == int(n):
            return f"₹{int(n):,}"
        return f"₹{n:,.2f}"
    except (TypeError, ValueError):
        return str(val)


def summary_for_room_patch(body: Mapping[str, Any], room: Mapping[str, Any]) -> str:
    num = room.get("number") or room.get("id") or "room"
    bits: list[str] = []
    if "basePrice" in body:
        bits.append(f"base price → {_money_inr(body.get('basePrice'))}")
    if "pricingRules" in body:
        bits.append("pricing rules updated")
    if "facilities" in body:
        bits.append("amenities updated")
    if "status" in body:
        bits.append(f"status → {body.get('status')}")
    if "number" in body:
        bits.append(f"renumbered to {body.get('number')}")
    if "floor" in body:
        bits.append(f"floor → {body.get('floor')}")
    if "notes" in body:
        bits.append("notes updated")
    if "urgentCleaning" in body:
        bits.append("urgent cleaning " + ("on" if body.get("urgentCleaning") else "off"))
    if not bits:
        bits.append("details updated")
    return f"Room {num}: " + "; ".join(bits)


def summary_for_room_create(room: Mapping[str, Any]) -> str:
    num = room.get("number") or room.get("id")
    price = room.get("basePrice")
    tail = f" at {_money_inr(price)}" if price is not None else ""
    return f"Added room {num}{tail}"


def summary_for_booking_create(booking: Mapping[str, Any]) -> str:
    guest = booking.get("guestName") or booking.get("guestId") or "Guest"
    room = booking.get("roomNumber") or booking.get("roomId") or "—"
    total = booking.get("totalAmount")
    amt = f", total {_money_inr(total)}" if total is not None else ""
    return f"Booking for {guest} · room {room}{amt}"


def summary_for_booking_patch(body: Mapping[str, Any], booking: Mapping[str, Any]) -> str:
    guest = booking.get("guestName") or booking.get("guestId") or "booking"
    bits: list[str] = []
    if "totalAmount" in body:
        bits.append(f"total → {_money_inr(body.get('totalAmount'))}")
    if "checkOut" in body:
        bits.append(f"checkout → {body.get('checkOut')}")
    if "guestsCount" in body:
        bits.append(f"guests → {body.get('guestsCount')}")
    if "specialRequests" in body:
        bits.append("special requests updated")
    if "companionIdProofs" in body:
        bits.append("companion ID docs updated")
    if not bits:
        bits.append("details updated")
    return f"{guest}: " + "; ".join(bits)


def summary_for_guest_upsert(guest: Mapping[str, Any]) -> str:
    name = guest.get("fullName") or guest.get("id") or "Guest"
    return f"Saved guest profile for {name}"


def summary_for_guest_invite(invite: Mapping[str, Any], body: Mapping[str, Any]) -> str:
    room = invite.get("roomId") or body.get("roomId") or "—"
    phone = body.get("phone") or invite.get("phone") or ""
    kind = invite.get("inviteKind") or body.get("inviteKind") or "check_in"
    label = "booking link" if kind == "book_room" else "check-in link"
    tail = f" to {phone}" if phone else ""
    return f"Sent WhatsApp {label} for room {room}{tail}"
"""WhatsApp alerts to property owner numbers after check-in / check-out."""
from __future__ import annotations

import logging
import uuid
from datetime import date
from typing import Literal

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.admin import Account
from app.db.models.hotel import HotelBooking, HotelEmployee, HotelGuest, HotelProperty, HotelRoom, HotelStaffRole
from app.db.models.identity import Organization
from app.domains.hotel.services.operations import _resolve_booking
from app.domains.hotel.services.owner_notify_store import owner_notify_for_property
from app.domains.hotel.services.whatsapp import normalize_whatsapp_recipient, send_whatsapp_text

logger = logging.getLogger(__name__)

StayEvent = Literal["check_in", "check_out", "stay_extended"]


def _dedupe_phones(raw: list[str], limit: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for phone in raw:
        key = normalize_whatsapp_recipient(phone)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(phone.strip())
        if len(out) >= limit:
            break
    return out


def resolve_owner_notify_phones(
    db: Session,
    settings: Settings,
    organization_id: uuid.UUID,
    property_row: HotelProperty | None = None,
    *,
    limit: int = 2,
) -> list[str]:
    """Up to two owner WhatsApp numbers for stay alerts (property DB first)."""
    collected: list[str] = []
    if property_row is not None:
        primary, secondary = owner_notify_for_property(db, property_row.id)
        for raw in (primary, secondary):
            if raw and str(raw).strip():
                collected.append(str(raw).strip())
    if collected:
        return _dedupe_phones(collected, limit)

    env_raw = (getattr(settings, "HOTEL_OWNER_NOTIFY_PHONES", None) or "").strip()
    if env_raw:
        for part in env_raw.split(","):
            p = part.strip()
            if p:
                collected.append(p)

    org = db.get(Organization, organization_id)
    if org and org.name:
        account = db.scalars(
            select(Account).where(Account.organization_name == org.name).limit(1)
        ).first()
        if account and (account.owner_phone or "").strip():
            collected.append(account.owner_phone.strip())

    manager_phones = db.scalars(
        select(HotelEmployee.phone)
        .join(HotelStaffRole, HotelStaffRole.id == HotelEmployee.staff_role_id)
        .where(
            and_(
                HotelEmployee.organization_id == organization_id,
                HotelEmployee.status == "active",
                HotelStaffRole.external_id == "manager",
                HotelEmployee.phone.isnot(None),
                HotelEmployee.phone != "",
            )
        )
    ).all()
    for phone in manager_phones:
        if phone and phone.strip():
            collected.append(phone.strip())

    return _dedupe_phones(collected, limit)


def _format_stay_message(
    *,
    event: StayEvent,
    property_name: str,
    room_number: str,
    guest_name: str,
    check_in: date,
    check_out: date,
    previous_check_out: date | None = None,
) -> str:
    if event == "stay_extended":
        prev = previous_check_out or check_out
        return (
            f"📅 Stay extended · {property_name}\n"
            f"Room {room_number} · {guest_name}\n"
            f"Checkout {_iso(prev)} → {_iso(check_out)}\n"
            f"Check-in {_iso(check_in)}"
        )
    verb = "Check-in" if event == "check_in" else "Check-out"
    emoji = "✅" if event == "check_in" else "👋"
    return (
        f"{emoji} {verb} · {property_name}\n"
        f"Room {room_number} · {guest_name}\n"
        f"Stay {_iso(check_in)} → {_iso(check_out)}"
    )


def _iso(d: date) -> str:
    return d.isoformat()


def notify_booking_stay_event(
    db: Session,
    settings: Settings,
    property_row: HotelProperty,
    booking_external_id: str,
    event: StayEvent,
    *,
    previous_check_out: date | None = None,
) -> dict:
    """
    Best-effort WhatsApp to owner numbers (does not raise on send failure).
    Returns {"notified": [...], "skipped": reason?, "failed": [...]}.
    """
    booking = _resolve_booking(db, property_row.id, booking_external_id)
    if not booking:
        return {"notified": [], "skipped": "booking_not_found"}

    guest = db.get(HotelGuest, booking.guest_id)
    room = db.get(HotelRoom, booking.room_id)
    if not guest or not room:
        return {"notified": [], "skipped": "guest_or_room_missing"}

    phones = resolve_owner_notify_phones(db, settings, property_row.organization_id, property_row)
    if not phones:
        return {"notified": [], "skipped": "no_owner_phones"}

    message = _format_stay_message(
        event=event,
        property_name=property_row.name,
        room_number=room.number,
        guest_name=guest.full_name,
        check_in=booking.check_in,
        check_out=booking.check_out,
        previous_check_out=previous_check_out,
    )

    provider = (settings.WHATSAPP_PROVIDER or "none").lower()
    if provider == "none":
        return {"notified": [], "skipped": "whatsapp_not_configured", "targets": phones}

    notified: list[str] = []
    failed: list[dict[str, str]] = []
    for phone in phones:
        try:
            send_whatsapp_text(settings, phone, message, property_id=property_row.external_id)
            notified.append(phone)
        except Exception as exc:
            logger.warning("owner stay WhatsApp failed to %s: %s", phone[-4:], exc)
            failed.append({"phone": phone, "error": str(exc)})

    return {"notified": notified, "failed": failed, "targets": phones}
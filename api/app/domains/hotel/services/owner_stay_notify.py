"""WhatsApp alerts to property owner numbers after check-in / check-out."""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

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

IST = ZoneInfo("Asia/Kolkata")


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


def _format_amount_display(raw: str | Decimal) -> str:
    value = Decimal(str(raw))
    integral = value.to_integral_value()
    if value == integral:
        return str(int(integral))
    return format(value.normalize(), "f")


def _format_owner_whatsapp_block(
    *,
    title: str,
    event_at: datetime,
    room_number: str,
    amount: str | Decimal,
    guest_name: str,
    phone: str,
    guests_count: int,
) -> str:
    """Owner alert layout (field labels match hotel reception template)."""
    ist = event_at.astimezone(IST)
    date_s = ist.strftime("%d/%m/%Y")
    time_s = ist.strftime("%I:%M%p").lower()
    phone_display = normalize_whatsapp_recipient(phone) or phone.strip()
    persons_s = f"-{max(guests_count, 0):02d}"
    return (
        f"{title}\n"
        f"Date:{date_s}\n"
        f"Time:{time_s}\n"
        f"Room:{room_number}\n"
        f"Amount:{_format_amount_display(amount)}\n"
        f"Name:{guest_name}\n"
        f"Number:{phone_display}\n"
        f"Number of persons:{persons_s}"
    )


def _format_stay_message(
    *,
    event: StayEvent,
    room_number: str,
    guest_name: str,
    phone: str,
    guests_count: int,
    amount: str | Decimal,
    check_in: date,
    check_out: date,
    previous_check_out: date | None = None,
    event_at: datetime | None = None,
) -> str:
    when = event_at or datetime.now(IST)
    common = dict(
        room_number=room_number,
        amount=amount,
        guest_name=guest_name,
        phone=phone,
        guests_count=guests_count,
    )
    if event == "check_in":
        body = _format_owner_whatsapp_block(title="Check in ✓", event_at=when, **common)
    elif event == "check_out":
        body = _format_owner_whatsapp_block(title="Check out", event_at=when, **common)
    else:
        block_at = datetime.combine(check_out, time(11, 0), tzinfo=IST)
        body = _format_owner_whatsapp_block(title="Stay update", event_at=block_at, **common)
        prev = previous_check_out or check_out
        prev_s = prev.strftime("%d/%m/%Y")
        new_s = check_out.strftime("%d/%m/%Y")
        return f"Stay extended (checkout {prev_s} → {new_s})\n{body}"
    return body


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
        room_number=room.number,
        guest_name=guest.full_name,
        phone=guest.phone or "",
        guests_count=booking.guests_count,
        amount=booking.total_amount,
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
"""Reservation confirmation bills via WhatsApp."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.hotel import HotelBooking, HotelGuest, HotelProperty, HotelReservation, HotelRoom, HotelRoomCategory
from app.domains.hotel.services.booking_bills import resolve_whatsapp_e164
from app.domains.hotel.services.errors import HotelValidationError
from app.domains.hotel.services.operations import _money
from app.domains.hotel.services.reservation_bill_image import render_reservation_confirmation_image
from app.domains.hotel.services.reservation_whatsapp import bill_whatsapp_from_notes
from app.domains.hotel.services.whatsapp import classify_whatsapp_send_failure, send_whatsapp_image

logger = logging.getLogger(__name__)


def resolve_bill_whatsapp_phone(
    reservation: HotelReservation,
    primary: HotelGuest,
    *,
    override: str | None = None,
) -> str:
    explicit = (override or "").strip()
    if explicit:
        return explicit
    from_notes = bill_whatsapp_from_notes(reservation.payment_notes)
    if from_notes:
        return from_notes
    return (primary.phone or "").strip()


def reservation_confirmation_bill(
    db: Session,
    prop: HotelProperty,
    reservation: HotelReservation,
    allocations: list[HotelBooking],
    *,
    whatsapp_phone: str | None = None,
) -> dict[str, Any]:
    primary = db.get(HotelGuest, reservation.primary_guest_id)
    if not primary or primary.property_id != prop.id:
        raise HotelValidationError("Primary guest not found for this reservation.")

    room_lines: list[dict[str, Any]] = []
    for booking in allocations:
        room = db.get(HotelRoom, booking.room_id)
        guest = db.get(HotelGuest, booking.guest_id)
        category = db.get(HotelRoomCategory, room.category_id) if room and room.category_id else None
        room_lines.append(
            {
                "roomNumber": room.number if room else "",
                "categoryName": category.name if category and category.property_id == prop.id else "",
                "guestName": guest.full_name if guest else "",
                "amount": float(_money(booking.total_amount)),
                "guestsCount": booking.guests_count,
            }
        )

    subtotal = float(_money(reservation.subtotal_amount))
    discount = float(_money(reservation.discount_amount))
    tax = float(_money(reservation.tax_amount))
    total = float(_money(reservation.total_amount))
    advance = float(_money(reservation.advance_paid))

    return {
        "hotelName": prop.name,
        "reservationId": reservation.external_id,
        "guestName": primary.full_name,
        "guestPhone": resolve_bill_whatsapp_phone(reservation, primary, override=whatsapp_phone),
        "checkIn": reservation.check_in.isoformat(),
        "checkOut": reservation.check_out.isoformat(),
        "nights": reservation.nights,
        "rooms": room_lines,
        "subtotal": subtotal,
        "discount": discount,
        "tax": tax,
        "total": total,
        "advancePaid": advance,
        "balanceDue": max(0.0, round(total - advance, 2)),
    }


def send_reservation_bill_whatsapp(settings: Settings, property_id: str, bill: dict, *, to: str | None = None) -> dict:
    phone = (to if to is not None else bill["guestPhone"]).strip()
    return send_whatsapp_image(
        settings,
        resolve_whatsapp_e164(phone),
        render_reservation_confirmation_image(bill),
        property_id=property_id,
    )


def try_send_reservation_confirmation_whatsapp(
    settings: Settings,
    db: Session,
    prop: HotelProperty,
    reservation: HotelReservation,
    allocations: list[HotelBooking],
    *,
    whatsapp_phone: str | None = None,
) -> dict[str, Any]:
    if reservation.pending_online_advance_paise:
        return {"sent": False, "reason": "awaiting_online_payment"}
    try:
        bill = reservation_confirmation_bill(
            db, prop, reservation, allocations, whatsapp_phone=whatsapp_phone
        )
        if not (bill["guestPhone"] or "").strip():
            return {"sent": False, "reason": "missing_phone"}
        return send_reservation_bill_whatsapp(settings, prop.external_id, bill)
    except HotelValidationError:
        return {"sent": False, "reason": "invalid_phone"}
    except Exception as exc:
        logger.warning(
            "Reservation confirmation WhatsApp failed for %s",
            reservation.external_id,
            exc_info=True,
        )
        reason = classify_whatsapp_send_failure(exc, settings)
        detail = str(exc).strip()[:200] if reason == "send_failed" else None
        payload: dict[str, Any] = {"sent": False, "reason": reason}
        if detail:
            payload["detail"] = detail
        return payload
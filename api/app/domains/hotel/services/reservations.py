"""Multi-room advance reservations (parent booking + per-room allocations)."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any, Mapping, Optional

from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session

from app.db.models.hotel import (
    HotelBooking,
    HotelGuest,
    HotelPayment,
    HotelProperty,
    HotelReservation,
    HotelRoom,
    HotelRoomCategory,
)
from app.domains.hotel.services.errors import HotelConflictError, HotelNotFoundError, HotelValidationError
from app.domains.hotel.services.id_proof import validate_guest_identity_documents
from app.core.config import Settings
from app.domains.hotel.services.reservation_advance import online_advance_paise_from_body
from app.domains.hotel.services.reservation_bills import try_send_reservation_confirmation_whatsapp
from app.domains.hotel.services.reservation_whatsapp import embed_bill_whatsapp_in_notes
from app.domains.hotel.services.room_pricing import split_facilities_and_pricing
from app.domains.hotel.services.stay_allotment import parse_allotment_times_from_special_requests
from app.domains.hotel.services.operations import (
    ACTIVE_BOOKING,
    _iso_date,
    _money,
    _nights,
    _resolve_guest,
    _resolve_room,
    booking_dates_overlap,
    new_external_id,
    upsert_hotel_guest,
    _map_guest,
)


RESERVATION_BLOCKED_STATUSES = ("maintenance",)


def _reservation_room_selectable(status: str) -> bool:
    """Advance booking relies on date overlap; only maintenance is a hard block."""
    return status not in RESERVATION_BLOCKED_STATUSES


def _line_subtotal(room: HotelRoom, nights: int, guests_count: int) -> float:
    del guests_count  # guest count is capped per category but does not change room rent
    return round(_money(room.base_price) * nights, 2)


def _room_has_overlap(
    db: Session,
    property_id: uuid.UUID,
    room_id: uuid.UUID,
    check_in: date,
    check_out: date,
) -> bool:
    hit = db.scalars(
        select(HotelBooking.id).where(
            and_(
                HotelBooking.property_id == property_id,
                HotelBooking.room_id == room_id,
                HotelBooking.status.in_(ACTIVE_BOOKING),
                booking_dates_overlap(check_in, check_out),
            )
        )
    ).first()
    return hit is not None


def _overlapping_bookings_by_room(
    db: Session,
    property_id: uuid.UUID,
    check_in: date,
    check_out: date,
) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """Active bookings that intersect [check_in, check_out), grouped by room."""
    hits = db.execute(
        select(HotelBooking, HotelGuest)
        .join(HotelGuest, HotelGuest.id == HotelBooking.guest_id)
        .where(
            and_(
                HotelBooking.property_id == property_id,
                HotelBooking.status.in_(ACTIVE_BOOKING),
                booking_dates_overlap(check_in, check_out),
            )
        )
        .order_by(HotelBooking.check_in)
    ).all()
    by_room: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for booking, guest in hits:
        allot_from, allot_to = parse_allotment_times_from_special_requests(booking.special_requests)
        by_room.setdefault(booking.room_id, []).append(
            {
                "bookingId": booking.external_id,
                "guestName": (guest.full_name or "").strip(),
                "guestPhone": (guest.phone or "").strip(),
                "checkIn": _iso_date(booking.check_in),
                "checkOut": _iso_date(booking.check_out),
                "status": booking.status,
                "allotFromTime": allot_from,
                "allotToTime": allot_to,
            }
        )
    return by_room


def _guest_from_body(
    db: Session,
    property: HotelProperty,
    guest_body: Mapping[str, Any],
) -> HotelGuest:
    saved = upsert_hotel_guest(db, property, dict(guest_body))
    guest = _resolve_guest(db, property.id, saved["id"])
    if not guest:
        raise HotelNotFoundError("Guest not found after save")
    return guest


def list_room_availability(
    db: Session,
    property: HotelProperty,
    check_in: str,
    check_out: str,
    *,
    category_id: Optional[str] = None,
    floor: Optional[int] = None,
    q: Optional[str] = None,
) -> dict:
    if str(check_out) <= str(check_in):
        raise HotelValidationError("checkOut must be after checkIn")
    check_in_date = date.fromisoformat(str(check_in)[:10])
    check_out_date = date.fromisoformat(str(check_out)[:10])
    if check_in_date < date.today():
        raise HotelValidationError("checkIn cannot be in the past")

    nights = _nights(check_in, check_out)
    rooms = db.scalars(select(HotelRoom).where(HotelRoom.property_id == property.id).order_by(HotelRoom.floor, HotelRoom.number)).all()
    categories = {
        c.id: c
        for c in db.scalars(select(HotelRoomCategory).where(HotelRoomCategory.property_id == property.id)).all()
    }
    overlaps_by_room = _overlapping_bookings_by_room(db, property.id, check_in_date, check_out_date)

    rows: list[dict] = []
    for room in rooms:
        category = categories.get(room.category_id)
        if category_id and category and category.external_id != category_id:
            continue
        if floor is not None and room.floor != floor:
            continue
        label = (room.number or "").lower()
        cat_name = (category.name if category else "").lower()
        if q:
            needle = q.lower().strip()
            if needle not in label and needle not in cat_name:
                continue

        conflicts = overlaps_by_room.get(room.id, [])
        overlap = bool(conflicts)
        maintenance = room.status in RESERVATION_BLOCKED_STATUSES
        available = not overlap and not maintenance
        status_reason = None
        if overlap:
            status_reason = "booked"
        elif maintenance:
            status_reason = room.status

        amenities, _, _ = split_facilities_and_pricing(room.facilities)
        rows.append(
            {
                "id": room.external_id,
                "number": room.number,
                "floor": room.floor,
                "categoryId": category.external_id if category else "",
                "categoryName": category.name if category else "",
                "maxGuests": category.max_guests if category else 2,
                "basePrice": _money(room.base_price),
                "pricePerNight": _money(room.base_price),
                "nights": nights,
                "lineSubtotal": _line_subtotal(room, nights, 1),
                "facilities": amenities,
                "roomStatus": room.status,
                "available": available,
                "unavailableReason": status_reason,
                "bookingConflicts": conflicts if conflicts else None,
            }
        )
    return {
        "checkIn": _iso_date(check_in_date),
        "checkOut": _iso_date(check_out_date),
        "nights": nights,
        "rooms": rows,
    }


def _map_reservation(
    db: Session,
    property: HotelProperty,
    reservation: HotelReservation,
    allocations: list[HotelBooking],
) -> dict:
    guest_by_id = {g.id: g for g in db.scalars(select(HotelGuest).where(HotelGuest.property_id == property.id)).all()}
    room_by_id = {r.id: r for r in db.scalars(select(HotelRoom).where(HotelRoom.property_id == property.id)).all()}
    primary = guest_by_id.get(reservation.primary_guest_id)

    room_lines = []
    for b in allocations:
        guest = guest_by_id.get(b.guest_id)
        room = room_by_id.get(b.room_id)
        room_lines.append(
            {
                "bookingId": b.external_id,
                "roomId": room.external_id if room else str(b.room_id),
                "roomNumber": room.number if room else "",
                "guestId": guest.external_id if guest else str(b.guest_id),
                "guestName": guest.full_name if guest else "",
                "guestsCount": b.guests_count,
                "adults": b.adults_count if b.adults_count is not None else b.guests_count,
                "children": b.children_count or 0,
                "status": b.status,
                "totalAmount": _money(b.total_amount),
                "specialRequests": b.special_requests,
            }
        )

    return {
        "id": reservation.external_id,
        "hotelId": property.external_id,
        "primaryGuestId": primary.external_id if primary else str(reservation.primary_guest_id),
        "primaryGuestName": primary.full_name if primary else "",
        "primaryGuest": _map_guest(primary, property.external_id) if primary else None,
        "checkIn": _iso_date(reservation.check_in),
        "checkOut": _iso_date(reservation.check_out),
        "nights": reservation.nights,
        "status": reservation.status,
        "source": reservation.source,
        "bookingDate": _iso_date(reservation.booking_date),
        "subtotalAmount": _money(reservation.subtotal_amount),
        "discountAmount": _money(reservation.discount_amount),
        "taxAmount": _money(reservation.tax_amount),
        "totalAmount": _money(reservation.total_amount),
        "advancePaid": _money(reservation.advance_paid),
        "pendingOnlineAdvancePaise": reservation.pending_online_advance_paise,
        "paymentReference": reservation.payment_reference,
        "paymentNotes": reservation.payment_notes,
        "rooms": room_lines,
    }


def get_hotel_reservation(db: Session, property: HotelProperty, reservation_external: str) -> Optional[dict]:
    reservation = db.scalars(
        select(HotelReservation).where(
            and_(HotelReservation.property_id == property.id, HotelReservation.external_id == reservation_external)
        )
    ).first()
    if not reservation:
        return None
    allocations = db.scalars(
        select(HotelBooking).where(HotelBooking.reservation_id == reservation.id).order_by(HotelBooking.external_id)
    ).all()
    return _map_reservation(db, property, reservation, list(allocations))


def quote_reservation_pricing(db: Session, property: HotelProperty, body: Mapping[str, Any]) -> dict:
    """Dry-run pricing for checkout (no persistence)."""
    preview = dict(body)
    preview["advancePaid"] = 0
    preview["paymentMethod"] = "online"
    check_in = str(body["checkIn"])[:10]
    check_out = str(body["checkOut"])[:10]
    nights = _nights(check_in, check_out)
    room_lines = body.get("rooms") or []
    subtotal = 0.0
    for line in room_lines:
        room = _resolve_room(db, property.id, str(line["roomId"]))
        if not room:
            raise HotelNotFoundError(f"Room not found: {line['roomId']}")
        adults = int(line.get("adults") or 1)
        children = int(line.get("children") or 0)
        guests_count = adults + children
        subtotal += _line_subtotal(room, nights, guests_count)
    subtotal = round(subtotal, 2)
    discount = max(0.0, float(body.get("discountAmount") or 0))
    tax_amount = max(0.0, float(body.get("taxAmount") or 0))
    if discount > subtotal:
        raise HotelValidationError("Discount cannot exceed subtotal")
    total = round(subtotal - discount + tax_amount, 2)
    advance_paise = online_advance_paise_from_body(grand_total_inr=total, body=body)
    return {
        "subtotalAmount": subtotal,
        "discountAmount": discount,
        "taxAmount": tax_amount,
        "totalAmount": total,
        "advancePaise": advance_paise,
        "advanceInr": advance_paise / 100.0,
        "currency": "INR",
    }


def create_hotel_reservation(
    db: Session,
    property: HotelProperty,
    body: Mapping[str, Any],
    *,
    settings: Settings | None = None,
) -> dict:
    check_in = str(body["checkIn"])[:10]
    check_out = str(body["checkOut"])[:10]
    if check_out <= check_in:
        raise HotelValidationError("checkOut must be after checkIn")
    check_in_date = date.fromisoformat(check_in)
    check_out_date = date.fromisoformat(check_out)
    if check_in_date < date.today():
        raise HotelValidationError("checkIn cannot be in the past")

    room_lines = body.get("rooms") or []
    if not room_lines:
        raise HotelValidationError("Select at least one room")

    room_ids = [str(line["roomId"]) for line in room_lines]
    if len(room_ids) != len(set(room_ids)):
        raise HotelValidationError("Duplicate room in selection")

    nights = _nights(check_in, check_out)
    today = date.today()
    discount = max(0.0, float(body.get("discountAmount") or 0))
    tax_amount = max(0.0, float(body.get("taxAmount") or 0))
    payment_method = str(body.get("paymentMethod") or "").strip().lower()
    online = payment_method == "online"
    advance = 0.0 if online else max(0.0, float(body.get("advancePaid") or 0))
    status = str(body.get("status") or "confirmed")
    source = str(body.get("source") or "walk_in")

    primary_guest_body = body.get("primaryGuest")
    if not primary_guest_body or not str(primary_guest_body.get("fullName", "")).strip():
        raise HotelValidationError("Primary guest details are required")

    use_primary_all = bool(body.get("usePrimaryGuestForAllRooms", True))
    validate_guest_identity_documents(primary_guest_body, "the primary guest", require_document=True)
    for line in room_lines:
        room_guest_body = line.get("guest")
        if room_guest_body and str(room_guest_body.get("fullName", "")).strip():
            validate_guest_identity_documents(room_guest_body, "the room guest", require_document=True)
        elif not use_primary_all:
            raise HotelValidationError("Enter guest details for each selected room")

    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:pid))"), {"pid": f"res:{property.id}"})

    primary_guest = _guest_from_body(db, property, primary_guest_body)

    resolved_rooms: list[tuple[Mapping[str, Any], HotelRoom, HotelRoomCategory | None]] = []
    subtotal = 0.0
    for line in room_lines:
        room = _resolve_room(db, property.id, str(line["roomId"]))
        if not room:
            raise HotelNotFoundError(f"Room not found: {line['roomId']}")
        category = db.get(HotelRoomCategory, room.category_id)
        adults = int(line.get("adults") or line.get("guestsCount") or 1)
        children = int(line.get("children") or 0)
        guests_count = adults + children
        if guests_count < 1:
            raise HotelValidationError("Each room needs at least one guest")
        if category and guests_count > category.max_guests:
            raise HotelValidationError(
                f"Room {room.number} allows at most {category.max_guests} guests (requested {guests_count})"
            )
        if _room_has_overlap(db, property.id, room.id, check_in_date, check_out_date):
            raise HotelConflictError(f"Room {room.number} is no longer available for these dates")
        if not _reservation_room_selectable(room.status):
            raise HotelConflictError(f"Room {room.number} is not bookable (status: {room.status})")
        line_total = _line_subtotal(room, nights, guests_count)
        subtotal += line_total
        resolved_rooms.append((line, room, category))

    subtotal = round(subtotal, 2)
    if discount > subtotal:
        raise HotelValidationError("Discount cannot exceed subtotal")
    total = round(subtotal - discount + tax_amount, 2)
    pending_online_paise: int | None = None
    if online:
        pending_online_paise = online_advance_paise_from_body(grand_total_inr=total, body=body)
        if pending_online_paise <= 0:
            raise HotelValidationError("Online payment requires a positive advance amount")
        if pending_online_paise > int(round(total * 100)):
            raise HotelValidationError("Advance exceeds reservation total")
    elif advance > total + 0.009:
        raise HotelValidationError("Advance paid cannot exceed total amount")

    reservation = HotelReservation(
        property_id=property.id,
        external_id=new_external_id("res"),
        primary_guest_id=primary_guest.id,
        check_in=check_in_date,
        check_out=check_out_date,
        nights=nights,
        status=status,
        source=source,
        booking_date=today,
        subtotal_amount=str(subtotal),
        discount_amount=str(discount),
        tax_amount=str(tax_amount),
        total_amount=str(total),
        advance_paid=str(advance),
        pending_online_advance_paise=pending_online_paise,
        payment_reference=body.get("paymentReference"),
        payment_notes=embed_bill_whatsapp_in_notes(
            body.get("paymentNotes"),
            str(body.get("billWhatsappPhone") or primary_guest_body.get("phone") or "").strip(),
        ),
    )
    db.add(reservation)
    db.flush()

    allocation_rows: list[HotelBooking] = []
    for line, room, _category in resolved_rooms:
        adults = int(line.get("adults") or line.get("guestsCount") or 1)
        children = int(line.get("children") or 0)
        guests_count = adults + children
        guest_body = line.get("guest")
        if guest_body and str(guest_body.get("fullName", "")).strip():
            room_guest = _guest_from_body(db, property, guest_body)
        elif use_primary_all:
            room_guest = primary_guest
        else:
            raise HotelValidationError(f"Guest details required for room {room.number}")

        line_total = _line_subtotal(room, nights, guests_count)
        booking = HotelBooking(
            property_id=property.id,
            external_id=new_external_id("b"),
            reservation_id=reservation.id,
            guest_id=room_guest.id,
            room_id=room.id,
            check_in=check_in_date,
            check_out=check_out_date,
            guests_count=guests_count,
            adults_count=adults,
            children_count=children,
            status=status,
            advance_paid="0",
            total_amount=str(line_total),
            special_requests=line.get("specialRequests"),
            created_at=today,
        )
        db.add(booking)
        allocation_rows.append(booking)

    db.flush()

    if advance > 0 and payment_method in ("cash", "card", "upi"):
        leader = allocation_rows[0]
        db.add(
            HotelPayment(
                property_id=property.id,
                external_id=new_external_id("p"),
                booking_id=leader.id,
                amount=str(advance),
                method=payment_method,
                paid_at=today,
                note=body.get("paymentNotes") or f"Advance for reservation {reservation.external_id}",
            )
        )

    db.commit()
    db.refresh(reservation)
    dto = _map_reservation(db, property, reservation, allocation_rows)
    if settings is not None:
        bill_wa = str(
            body.get("billWhatsappPhone") or primary_guest_body.get("phone") or ""
        ).strip()
        dto["guestBillWhatsapp"] = try_send_reservation_confirmation_whatsapp(
            settings,
            db,
            property,
            reservation,
            allocation_rows,
            whatsapp_phone=bill_wa or None,
        )
    return dto


def _resolve_reservation(db: Session, property_id: uuid.UUID, external_id: str) -> HotelReservation | None:
    return db.scalars(
        select(HotelReservation).where(
            and_(HotelReservation.property_id == property_id, HotelReservation.external_id == external_id)
        )
    ).first()


def _allocations_for_reservation(db: Session, reservation_id: uuid.UUID) -> list[HotelBooking]:
    return list(
        db.scalars(
            select(HotelBooking)
            .where(HotelBooking.reservation_id == reservation_id)
            .order_by(HotelBooking.external_id)
        )
    )


def _repriced_reservation_totals(
    reservation: HotelReservation,
    *,
    removed_subtotal: float,
) -> tuple[float, float, float, float]:
    old_sub = float(_money(reservation.subtotal_amount))
    old_disc = float(_money(reservation.discount_amount))
    old_tax = float(_money(reservation.tax_amount))
    new_sub = round(max(0.0, old_sub - removed_subtotal), 2)
    if old_sub > 0 and new_sub < old_sub:
        ratio = new_sub / old_sub
        new_disc = round(old_disc * ratio, 2)
        new_tax = round(old_tax * ratio, 2)
    else:
        new_disc = 0.0 if new_sub <= 0 else old_disc
        new_tax = 0.0 if new_sub <= 0 else old_tax
    new_total = round(max(0.0, new_sub - new_disc + new_tax), 2)
    return new_sub, new_disc, new_tax, new_total


def quote_cancel_reservation_rooms(
    db: Session,
    property: HotelProperty,
    reservation_external: str,
    booking_ids: list[str],
) -> dict[str, Any]:
    reservation = _resolve_reservation(db, property.id, reservation_external)
    if not reservation:
        raise HotelNotFoundError("Reservation not found")
    if reservation.status == "cancelled":
        raise HotelConflictError("Reservation is already cancelled")

    cancel_set = {str(x).strip() for x in booking_ids if str(x).strip()}
    if not cancel_set:
        raise HotelValidationError("Select at least one room to cancel")

    allocations = _allocations_for_reservation(db, reservation.id)
    active = [b for b in allocations if b.status not in ("cancelled", "checked_out")]
    cancel_rows = [b for b in active if b.external_id in cancel_set]
    if len(cancel_rows) != len(cancel_set):
        raise HotelValidationError("One or more room bookings were not found on this reservation")
    if any(b.status == "checked_in" for b in cancel_rows):
        raise HotelConflictError("Cannot cancel rooms that are already checked in")
    if len(cancel_rows) >= len(active):
        full_cancel = True
    else:
        full_cancel = False

    removed_subtotal = sum(_money(b.total_amount) for b in cancel_rows)
    advance = float(_money(reservation.advance_paid))
    old_total = float(_money(reservation.total_amount))
    new_sub, new_disc, new_tax, new_total = _repriced_reservation_totals(
        reservation, removed_subtotal=removed_subtotal
    )
    excess_advance = round(max(0.0, advance - new_total), 2)
    balance_due = round(max(0.0, new_total - advance), 2)
    # After cancel, advance on the reservation is capped at the new total (excess refunded or retained).
    advance_after_settlement = round(new_total if excess_advance > 0 else advance, 2)
    balance_after_settlement = round(max(0.0, new_total - advance_after_settlement), 2)

    remaining = [b for b in active if b.external_id not in cancel_set]

    return {
        "reservationId": reservation.external_id,
        "cancelBookingIds": [b.external_id for b in cancel_rows],
        "remainingRoomCount": len(remaining),
        "cancellingAllRooms": full_cancel,
        "previousTotal": old_total,
        "newSubtotalAmount": new_sub,
        "newDiscountAmount": new_disc,
        "newTaxAmount": new_tax,
        "newTotalAmount": new_total,
        "advancePaid": advance,
        "excessAdvance": excess_advance,
        "balanceDue": balance_due,
        "advancePaidAfterSettlement": advance_after_settlement,
        "balanceDueAfterSettlement": balance_after_settlement,
        "fullyPaidAfterSettlement": balance_after_settlement <= 0.009 and not full_cancel,
        "refundExcessAdvance": None,
    }


def cancel_reservation_rooms(
    db: Session,
    property: HotelProperty,
    reservation_external: str,
    body: Mapping[str, Any],
) -> dict[str, Any]:
    reservation = _resolve_reservation(db, property.id, reservation_external)
    if not reservation:
        raise HotelNotFoundError("Reservation not found")
    if reservation.status == "cancelled":
        raise HotelConflictError("Reservation is already cancelled")

    booking_ids = [str(x).strip() for x in (body.get("bookingIds") or []) if str(x).strip()]
    refund_excess = bool(body.get("refundExcessAdvance"))
    staff_note = str(body.get("note") or "").strip()

    quote = quote_cancel_reservation_rooms(db, property, reservation_external, booking_ids)
    excess = float(quote["excessAdvance"])
    advance = float(quote["advancePaid"])
    new_total = float(quote["newTotalAmount"])

    today = date.today()
    cancel_set = set(quote["cancelBookingIds"])

    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:pid))"), {"pid": f"res:{property.id}"})

    allocations = _allocations_for_reservation(db, reservation.id)
    for booking in allocations:
        if booking.external_id not in cancel_set:
            continue
        if booking.status == "checked_in":
            raise HotelConflictError("Cannot cancel checked-in room")
        booking.status = "cancelled"
        room = db.get(HotelRoom, booking.room_id)
        if room and room.status in ("occupied", "reserved"):
            room.status = "available"
            room.updated_at = datetime.now(timezone.utc)

    reservation.subtotal_amount = str(quote["newSubtotalAmount"])
    reservation.discount_amount = str(quote["newDiscountAmount"])
    reservation.tax_amount = str(quote["newTaxAmount"])
    reservation.total_amount = str(new_total)

    note_lines: list[str] = []
    if excess > 0:
        capped_advance = str(round(new_total, 2))
        if refund_excess:
            reservation.advance_paid = capped_advance
            note_lines.append(f"Refunded excess advance ₹{excess:.2f} to guest after room cancellation.")
        else:
            reservation.advance_paid = capped_advance
            note_lines.append(
                f"Excess advance ₹{excess:.2f} retained by hotel (not refunded). "
                f"Remaining stay recorded as fully paid (₹{new_total:.2f})."
            )
    if staff_note:
        note_lines.append(staff_note)
    if note_lines:
        existing = (reservation.payment_notes or "").strip()
        reservation.payment_notes = "\n".join(note_lines + ([existing] if existing else []))

    if quote["cancellingAllRooms"]:
        reservation.status = "cancelled"
    elif reservation.status not in ("cancelled", "checked_out"):
        reservation.status = "confirmed"

    reservation.updated_at = datetime.now(timezone.utc)
    db.commit()

    dto = _map_reservation(db, property, reservation, _allocations_for_reservation(db, reservation.id))
    dto["cancelSummary"] = {
        **quote,
        "refundExcessAdvance": refund_excess,
        "advancePaidAfter": _money(reservation.advance_paid),
        "refundedAmount": excess if refund_excess and excess > 0 else 0,
        "retainedExcess": excess if not refund_excess and excess > 0 else 0,
    }
    return dto
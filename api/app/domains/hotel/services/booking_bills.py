from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.hotel import HotelBooking, HotelFoodGuestCheckout, HotelFoodOrder, HotelGuest, HotelProperty, HotelRoom, HotelRoomCategory
from app.domains.hotel.services.booking_bill_image import render_booking_bill_image
from app.domains.hotel.services.errors import HotelNotFoundError, HotelValidationError
from app.domains.hotel.services.whatsapp import normalize_whatsapp_recipient, send_whatsapp_image

HOTEL_TIMEZONE = ZoneInfo("Asia/Kolkata")
STAY_STATUSES = ("checked_in", "checked_out")


def active_food_booking(db: Session, prop: HotelProperty, room_ref: str | None, room_number: str | None) -> str | None:
    if not room_ref and not room_number:
        return None
    room_match = HotelRoom.external_id == room_ref if room_ref else HotelRoom.number == room_number
    today = datetime.now(HOTEL_TIMEZONE).date()
    bookings = list(db.scalars(select(HotelBooking.external_id).join(HotelRoom, HotelBooking.room_id == HotelRoom.id).where(
        HotelBooking.property_id == prop.id,
        HotelRoom.property_id == prop.id,
        room_match,
        HotelBooking.status == "checked_in",
        HotelBooking.check_in <= today,
    ).limit(2)))
    return bookings[0] if len(bookings) == 1 else None


def _food_orders(db: Session, booking: HotelBooking, room: HotelRoom) -> tuple[list[HotelFoodOrder], int]:
    start = datetime.combine(booking.check_in, time.min, tzinfo=HOTEL_TIMEZONE)
    end = datetime.combine(booking.check_out + timedelta(days=1), time.min, tzinfo=HOTEL_TIMEZONE)
    room_match = or_(
        HotelFoodOrder.room_external_id == room.external_id,
        and_(HotelFoodOrder.room_external_id.is_(None), HotelFoodOrder.room_number == room.number),
    )
    rows = db.scalars(select(HotelFoodOrder).where(
        HotelFoodOrder.property_id == booking.property_id,
        HotelFoodOrder.status != "cancelled",
        or_(HotelFoodOrder.guest_meta["bookingId"].as_string() == booking.external_id,
            and_(room_match, HotelFoodOrder.created_at >= start, HotelFoodOrder.created_at < end)),
    ).order_by(HotelFoodOrder.created_at, HotelFoodOrder.external_id))
    competitors = list(db.execute(select(HotelBooking.check_in, HotelBooking.check_out).where(
        HotelBooking.property_id == booking.property_id,
        HotelBooking.room_id == room.id,
        HotelBooking.id != booking.id,
        HotelBooking.status.in_(STAY_STATUSES),
        HotelBooking.check_in <= booking.check_out,
        HotelBooking.check_out >= booking.check_in,
    )))
    orders = []
    ambiguous = 0
    for row in rows:
        meta = row.guest_meta if isinstance(row.guest_meta, dict) else {}
        if "bookingId" in meta:
            if meta["bookingId"] == booking.external_id:
                orders.append(row)
            continue
        if booking.status not in STAY_STATUSES or not row.created_at:
            continue
        day = row.created_at.astimezone(HOTEL_TIMEZONE).date()
        if any(arrival <= day <= departure for arrival, departure in competitors):
            ambiguous += 1
        else:
            orders.append(row)
    return orders, ambiguous


def _food_payment(db: Session, order: HotelFoodOrder) -> str:
    meta = order.guest_meta if isinstance(order.guest_meta, dict) else {}
    if meta.get("billPayment") in ("room", "paid", "review"):
        return meta["billPayment"]
    if order.source != "guest":
        return "review"
    legacy_payment = re.search(r"\bRazorpay:\s*(pay_\w+)", order.note or "", re.IGNORECASE)
    if legacy_payment:
        checkout = db.get(HotelFoodGuestCheckout, order.session_id)
        if (checkout and checkout.property_id == order.property_id
                and checkout.razorpay_payment_id == legacy_payment[1]
                and checkout.total_paise == Decimal(order.total_inr) * 100):
            return "paid"
        return "review"
    return "room" if meta.get("paymentMethod") == "room" else "review"


def _itemize_order(items: list, order_amount: Decimal) -> list[dict]:
    lines = []
    total = Decimal("0")
    for item in items:
        if not isinstance(item, dict) or not item.get("name"):
            return []
        try:
            quantity = Decimal(str(item.get("quantity")))
            price = Decimal(str(item.get("priceInr", item.get("price"))))
            if not quantity.is_finite() or not price.is_finite() or quantity < 1 or price < 0:
                return []
            if quantity != quantity.to_integral_value():
                return []
            amount = (quantity * price).quantize(Decimal("0.01"))
        except InvalidOperation:
            return []
        total += amount
        lines.append({"name": str(item["name"]), "quantity": int(quantity), "unitPrice": float(price), "amount": float(amount)})
    return lines if total == order_amount else []


def booking_bill(db: Session, prop: HotelProperty, booking: HotelBooking) -> dict:
    if booking.status == "cancelled":
        raise HotelValidationError("Cancelled bookings do not have a stay bill.")
    room = db.get(HotelRoom, booking.room_id)
    guest = db.get(HotelGuest, booking.guest_id)
    if not room or room.property_id != prop.id or not guest or guest.property_id != prop.id:
        raise HotelNotFoundError("Booking room or guest not found in this property.")
    category = db.get(HotelRoomCategory, room.category_id) if room.category_id else None

    orders, ambiguous = _food_orders(db, booking, room)
    food_due = food_paid = food_review = Decimal("0")
    lines = []
    for order in orders:
        amount = Decimal(order.total_inr)
        payment = _food_payment(db, order)
        if payment == "room":
            food_due += amount
        elif payment == "paid":
            food_paid += amount
        else:
            food_review += amount
        items = order.items if isinstance(order.items, list) else []
        description = ", ".join(f"{line.get('quantity', 1)} × {line['name']}" for line in items if isinstance(line, dict) and line.get("name"))
        lines.append({"id": order.external_id, "description": description or "Food order", "amount": float(amount),
                      "payment": payment, "items": _itemize_order(items, amount)})

    room_charge = Decimal(booking.total_amount)
    room_paid = Decimal(booking.advance_paid or 0)
    return {
        "hotelName": prop.name, "bookingId": booking.external_id, "guestName": guest.full_name,
        "guestPhone": guest.phone or "", "roomNumber": room.number,
        "roomCategory": category.name if category and category.property_id == prop.id else "",
        "checkoutComplete": booking.status == "checked_out",
        "checkIn": booking.check_in.isoformat(), "checkOut": booking.check_out.isoformat(),
        "roomCharge": float(room_charge), "roomPaid": float(room_paid), "foodPaid": float(food_paid),
        "foodDue": float(food_due), "foodReview": float(food_review), "unassignedOrders": ambiguous,
        "totalDue": float(max(Decimal("0"), room_charge - room_paid) + food_due), "foodOrders": lines,
    }


def resolve_whatsapp_e164(phone: str) -> str:
    raw = phone.strip()
    international = raw.startswith(("+", "00"))
    if not raw or any(char not in "0123456789 ()-." for char in raw.removeprefix("+")):
        raise HotelValidationError("Enter a valid WhatsApp mobile number.")
    recipient = normalize_whatsapp_recipient(raw.removeprefix("00"))
    if not international and len(recipient) == 11 and recipient.startswith("0"):
        recipient = recipient[1:]
    if not international and len(recipient) == 10:
        recipient = "91" + recipient
    minimum_length = 8 if international else 11
    if recipient.startswith("0") or not minimum_length <= len(recipient) <= 15:
        raise HotelValidationError("Enter a valid WhatsApp mobile number with its country code.")
    return f"+{recipient}"


def send_booking_bill_whatsapp(settings: Settings, property_id: str, bill: dict, *, to: str | None = None) -> dict:
    phone = (to if to is not None else bill["guestPhone"]).strip()
    return send_whatsapp_image(
        settings,
        resolve_whatsapp_e164(phone),
        render_booking_bill_image(bill),
        property_id=property_id,
    )

"""PNG reservation confirmation bill (multi-room advance booking)."""
from __future__ import annotations

from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from app.domains.hotel.services.booking_bill_image import (
    GREEN,
    INK,
    LAVENDER,
    LINE,
    MINT,
    MUTED,
    PURPLE,
    WIDTH,
    WHITE,
    _BillImage,
    _date,
    _font,
    _money,
)


def _draw_reservation_header(layout: _BillImage, bill: dict) -> None:
    draw, text = layout.draw, layout.text
    layout.wave(135)
    draw.line([(56, 109), (56, 94), (69, 84), (69, 109)], fill=PURPLE, width=6)
    draw.line([(76, 109), (76, 70), (93, 56), (110, 70), (110, 109)], fill=PURPLE, width=6)
    draw.line((93, 69, 93, 109), fill=PURPLE, width=5)
    text(127, 57, bill["hotelName"], 34, bold=True, color=PURPLE, width=500)
    text(128, 103, "Reservation confirmation", 19, color=MUTED)

    draw.rounded_rectangle((650, 39, 914, 135), radius=17, fill=LAVENDER)
    text(666, 52, "Reservation ID", 16, color=MUTED)
    text(666, 75, bill["reservationId"], 22, bold=True, width=232)
    today = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y")
    text(666, 108, f"Generated {today}", 16, color=MUTED)

    draw.ellipse((47, 191, 111, 255), fill=LAVENDER)
    draw.ellipse((69, 202, 89, 222), fill="#6752D6")
    draw.rounded_rectangle((60, 226, 98, 245), radius=10, fill="#6752D6")
    text(128, 188, "Guest name", 16, color=MUTED)
    text(128, 212, bill["guestName"], 23, bold=True, width=270)
    phone = (bill.get("guestPhone") or "").strip()
    if phone:
        text(128, 246, "Contact", 16, color=MUTED)
        text(128, 269, phone, 21, bold=True, width=270)
    else:
        text(128, 246, "Stay", 16, color=MUTED)
        text(
            128,
            269,
            f"{bill['nights']} {'night' if bill['nights'] == 1 else 'nights'}",
            21,
            bold=True,
            width=270,
        )

    draw.line((422, 185, 422, 289), fill=LINE, width=2)
    for y, label, value in (
        (188, "Check-in", bill["checkIn"]),
        (246, "Check-out", bill["checkOut"]),
    ):
        draw.rounded_rectangle((451, y + 2, 475, y + 25), radius=3, outline=PURPLE, width=2)
        draw.line((452, y + 9, 474, y + 9), fill=PURPLE, width=2)
        draw.line((457, y, 457, y + 6), fill=PURPLE, width=3)
        draw.line((468, y, 468, y + 6), fill=PURPLE, width=3)
        text(490, y, label, 16, color=MUTED)
        text(490, y + 24, _date(value), 21, bold=True)

    draw.rounded_rectangle((692, 190, 914, 229), radius=14, fill=MINT)
    draw.ellipse((708, 200, 727, 219), fill=GREEN)
    draw.line([(712, 210), (716, 214), (722, 205)], fill=WHITE, width=2)
    text(735, 201, "Reservation confirmed", 17, bold=True, color=GREEN)

    draw.line((45, 310, 915, 310), fill=LINE, width=2)


def _draw_room_lines(layout: _BillImage, y: int, bill: dict) -> int:
    draw, text = layout.draw, layout.text
    rooms = bill.get("rooms") or []
    layout.section(y, "Room rent", bill["subtotal"], "room")
    y += 47
    draw.rounded_rectangle((120, y, 895, y + 34), radius=7, fill=LAVENDER)
    text(132, y + 8, "Room", 17, bold=True, color=MUTED)
    text(520, y + 8, "Guest", 17, bold=True, color=MUTED)
    text(640, y + 8, "Guests", 17, bold=True, color=MUTED, anchor="mt")
    text(883, y + 8, "Amount", 17, bold=True, color=MUTED, anchor="rt")
    y += 38
    for row in rooms:
        room_label = f"Room {row.get('roomNumber', '')}"
        if row.get("categoryName"):
            room_label += f" · {row['categoryName']}"
        guest_label = row.get("guestName") or bill["guestName"]
        if guest_label == bill["guestName"]:
            guest_label = "—"
        guests_count = row.get("guestsCount")
        guests_label = str(guests_count) if guests_count else "—"
        text(132, y + 8, room_label, 19, width=370)
        text(520, y + 8, guest_label, 19, color=MUTED if guest_label == "—" else INK, width=100)
        text(640, y + 8, guests_label, 19, anchor="mt", width=48)
        text(883, y + 8, _money(float(row.get("amount") or 0)), 19, bold=True, anchor="rt")
        draw.line((132, y + 34, 883, y + 34), fill=LINE)
        y += 37

    discount = float(bill.get("discount") or 0)
    tax = float(bill.get("tax") or 0)
    if discount or tax:
        y += 4
    if discount:
        layout.pair(132, 883, y + 8, "Discount", discount)
        y += 37
    if tax:
        layout.pair(132, 883, y + 8, "Taxes & fees", tax)
        y += 37
    if rooms:
        layout.subtotal(y + 3, "Rooms subtotal", bill["subtotal"])
        y += 52
    return y


def _draw_payment_panel(layout: _BillImage, y: int, bill: dict) -> int:
    draw, text = layout.draw, layout.text
    advance = float(bill.get("advancePaid") or 0)
    balance = float(bill.get("balanceDue") or 0)
    total = float(bill.get("total") or 0)

    draw.rounded_rectangle((45, y, 470, y + 118), radius=18, fill=LAVENDER)
    text(66, y + 18, "Amount summary", 24, bold=True, color=PURPLE)
    layout.pair(66, 449, y + 58, "Grand total", total)
    draw.line((66, y + 94, 448, y + 94), fill="#C2BDF1", width=2)
    text(66, y + 102, "Inclusive of all listed charges", 16, color=MUTED)

    panel_top = y
    draw.rounded_rectangle((490, panel_top, 915, panel_top + 118), radius=18, fill="#EDF0FE")
    text(511, panel_top + 14, "Payment details", 23, bold=True, color=PURPLE)
    layout.pair(511, 895, panel_top + 48, "Advance paid", advance)

    balance_y = panel_top + 82
    draw.rounded_rectangle((490, balance_y, 915, balance_y + 72), radius=18, fill=MINT)
    text(511, balance_y + 20, "Balance payable", 22, bold=True, color=GREEN)
    balance_str = _money(balance)
    size = min(34, int(181 * 34 / max(_font(34, True).getlength(balance_str), 1)))
    text(895, balance_y + 16 + (34 - size) // 2, balance_str, size, bold=True, color=GREEN, anchor="rt")

    if advance <= 0.009 and balance > 0.009:
        draw.rounded_rectangle((66, panel_top + 82, 448, panel_top + 118), radius=12, fill=WHITE, outline=LINE, width=1)
        text(78, panel_top + 94, "Pay balance at check-in", 16, color=MUTED)

    return balance_y + 72 + 28


def render_reservation_confirmation_image(bill: dict) -> bytes:
    rooms = bill.get("rooms") or []
    extra_rows = (1 if float(bill.get("discount") or 0) else 0) + (1 if float(bill.get("tax") or 0) else 0)
    height = 338 + 47 + 38 + len(rooms) * 37 + extra_rows * 37 + (52 if rooms else 0) + 146 + 100
    layout = _BillImage(height)
    text = layout.text

    _draw_reservation_header(layout, bill)
    y = 338
    y = _draw_room_lines(layout, y, bill)
    y += 12
    y = _draw_payment_panel(layout, y, bill)

    layout.wave(y + 16)
    text(WIDTH // 2, y + 39, "Thank you — we look forward to your stay!", 23, bold=True, color=PURPLE, anchor="mt")
    out = BytesIO()
    layout.image.save(out, format="PNG", optimize=True)
    return out.getvalue()
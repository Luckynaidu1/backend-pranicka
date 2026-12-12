from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
from io import BytesIO
from math import sin
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = Path(__file__).resolve().parent.parent / "assets"
WIDTH = 960
INK = "#15143E"
MUTED = "#525E87"
PURPLE = "#4329AC"
LINE = "#DCE2F4"
LAVENDER = "#EAEAFE"
GREEN = "#077348"
MINT = "#DBF4EB"
WHITE = "#FEFDFF"


@lru_cache(maxsize=32)
def _font(size: int, bold: bool):
    weight = "Bold" if bold else "Regular"
    return ImageFont.truetype(str(FONT_DIR / f"NotoSans-{weight}.ttf"), size)


def _money(value: float) -> str:
    return f"₹{value:,.2f}"


def _date(value: str) -> str:
    return date.fromisoformat(value).strftime("%d %b %Y")


class _BillImage:
    def __init__(self, height: int):
        self.image = Image.new("RGB", (WIDTH, height), "#EEF1FC")
        self.draw = ImageDraw.Draw(self.image)
        self.draw.rounded_rectangle((20, 18, 940, height - 25), radius=24, fill=WHITE)

    def text(self, x, y, value, size=22, *, bold=False, color=INK, anchor="lt", width=None):
        font = _font(size, bold)
        value = " ".join(str(value).split())
        if width and font.getlength(value) > width:
            left, right = 0, len(value)
            while left < right:
                middle = (left + right + 1) // 2
                if font.getlength(value[:middle] + "…") <= width:
                    left = middle
                else:
                    right = middle - 1
            value = value[:left].rstrip() + "…"
        self.draw.text((x, y), value, font=font, fill=color, anchor=anchor)

    def wave(self, y):
        points = [(x, int(y + 9 * sin(x / 104) - 15 * sin(x / 198))) for x in range(21, 941, 4)]
        self.draw.polygon(points + [(937, y + 28), (21, y + 28)], fill="#F0EFFE")

    def pair(self, x, right, y, label, amount, *, bold=False):
        value = _money(amount)
        width = int(_font(21, bold).getlength(value)) + 16
        self.text(x, y, label, 21, bold=bold, width=right - x - width)
        self.text(right, y, value, 21, bold=bold, anchor="rt")

    def section(self, y, title, amount, icon):
        self.draw.rounded_rectangle((45, y - 5, 102, y + 48), radius=14, fill=LAVENDER)
        if icon == "room":
            self.draw.rounded_rectangle((57, y + 17, 90, y + 31), 4, fill=PURPLE)
            self.draw.rounded_rectangle((59, y + 8, 88, y + 15), 3, outline=PURPLE, width=3)
            self.draw.line((58, y + 27, 58, y + 37), fill=PURPLE, width=4)
            self.draw.line((89, y + 27, 89, y + 37), fill=PURPLE, width=4)
        else:
            self.draw.line((64, y + 9, 64, y + 36), fill=PURPLE, width=4)
            self.draw.arc((58, y + 5, 70, y + 23), 0, 180, fill=PURPLE, width=3)
            self.draw.line((83, y + 9, 83, y + 36), fill=PURPLE, width=4)
            self.draw.rounded_rectangle((76, y + 8, 85, y + 25), 4, fill=PURPLE)
        self.text(120, y, title, 26, bold=True)
        self.text(895, y, _money(amount), 26, bold=True, anchor="rt")
        self.draw.line((120, y + 38, 895, y + 38), fill=LINE, width=2)

    def subtotal(self, y, label, amount):
        self.draw.rounded_rectangle((120, y, 895, y + 40), radius=8, fill="#E8EDFC")
        self.pair(132, 883, y + 10, label, amount, bold=True)


def _draw_header(layout: _BillImage, bill: dict):
    draw, text = layout.draw, layout.text
    layout.wave(135)
    draw.line([(56, 109), (56, 94), (69, 84), (69, 109)], fill=PURPLE, width=6)
    draw.line([(76, 109), (76, 70), (93, 56), (110, 70), (110, 109)], fill=PURPLE, width=6)
    draw.line((93, 69, 93, 109), fill=PURPLE, width=5)
    text(127, 57, bill["hotelName"], 34, bold=True, color=PURPLE, width=500)
    text(128, 103, "Hotel stay bill", 19, color=MUTED)
    draw.rounded_rectangle((650, 39, 914, 135), radius=17, fill=LAVENDER)
    text(666, 52, "Booking reference", 16, color=MUTED)
    text(666, 75, bill["bookingId"], 22, bold=True, width=232)
    today = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y")
    text(666, 108, f"Generated {today}", 16, color=MUTED)

    draw.ellipse((47, 191, 111, 255), fill=LAVENDER)
    draw.ellipse((69, 202, 89, 222), fill="#6752D6")
    draw.rounded_rectangle((60, 226, 98, 245), radius=10, fill="#6752D6")
    text(128, 188, "Guest name", 16, color=MUTED)
    text(128, 212, bill["guestName"], 23, bold=True, width=270)
    text(128, 246, "Room", 16, color=MUTED)
    room = bill["roomNumber"]
    if bill["roomCategory"]:
        room += f" · {bill['roomCategory']}"
    text(128, 269, room, 21, bold=True, width=270)
    draw.line((422, 185, 422, 289), fill=LINE, width=2)
    for y, label, value in ((188, "Check-in", bill["checkIn"]), (246, "Check-out", bill["checkOut"])):
        draw.rounded_rectangle((451, y + 2, 475, y + 25), radius=3, outline=PURPLE, width=2)
        draw.line((452, y + 9, 474, y + 9), fill=PURPLE, width=2)
        draw.line((457, y, 457, y + 6), fill=PURPLE, width=3)
        draw.line((468, y, 468, y + 6), fill=PURPLE, width=3)
        text(490, y, label, 16, color=MUTED)
        text(490, y + 24, _date(value), 21, bold=True)
    if bill["checkoutComplete"]:
        draw.rounded_rectangle((692, 190, 914, 229), radius=14, fill=MINT)
        draw.ellipse((708, 200, 727, 219), fill=GREEN)
        draw.line([(712, 210), (716, 214), (722, 205)], fill=WHITE, width=2)
        text(735, 201, "Checkout completed", 17, bold=True, color=GREEN)
    else:
        draw.rounded_rectangle((731, 190, 914, 229), radius=14, fill=LAVENDER)
        text(822, 201, "Stay bill preview", 17, bold=True, color=PURPLE, anchor="mt")
    draw.line((45, 310, 915, 310), fill=LINE, width=2)


def _draw_food(layout: _BillImage, y: int, bill: dict, rows: list, *, show_review: bool):
    draw, text = layout.draw, layout.text
    food_total = bill["foodDue"] + bill["foodPaid"]
    layout.section(y, "Food & restaurant charges", food_total, "food")
    y += 47
    draw.rounded_rectangle((120, y, 895, y + 34), radius=7, fill=LAVENDER)
    text(132, y + 8, "Item", 17, bold=True, color=MUTED)
    text(567, y + 8, "Qty", 17, bold=True, color=MUTED, anchor="mt")
    text(718, y + 8, "Unit price", 17, bold=True, color=MUTED, anchor="rt")
    text(883, y + 8, "Amount", 17, bold=True, color=MUTED, anchor="rt")
    y += 38
    for name, quantity, price, amount, payment in rows:
        label = {"paid": " · Paid separately", "review": " · Awaiting confirmation"}.get(payment, "")
        text(132, y + 8, name + label, 19, color=MUTED if payment == "review" else INK, width=399)
        if quantity is not None:
            text(567, y + 8, quantity, 19, anchor="mt", width=84)
            text(718, y + 8, _money(price), 19, anchor="rt", width=117)
        text(883, y + 8, _money(amount), 19, anchor="rt")
        draw.line((132, y + 34, 883, y + 34), fill=LINE)
        y += 37
    layout.subtotal(y + 3, "Confirmed food subtotal", food_total)
    y += 52
    if show_review:
        text(132, y + 3, f"Awaiting payment confirmation (excluded)  {_money(bill['foodReview'])}", 17, color=MUTED)
        y += 28
    if bill["unassignedOrders"]:
        text(132, y + 3, "Unassigned food orders were excluded from this bill.", 17, color=MUTED)


def _draw_summary(layout: _BillImage, y: int, bill: dict, *, has_food: bool):
    draw, text = layout.draw, layout.text
    food_total = bill["foodDue"] + bill["foodPaid"]
    food_row_height = 34 if has_food else 0
    draw.rounded_rectangle((45, y, 470, y + 161 + food_row_height), radius=18, fill=LAVENDER)
    text(66, y + 18, "Bill summary", 24, bold=True, color=PURPLE)
    layout.pair(66, 449, y + 57, "Room charges", bill["roomCharge"])
    if has_food:
        layout.pair(66, 449, y + 91, "Confirmed food", food_total)
    divider_y = y + 93 + food_row_height
    draw.line((66, divider_y, 448, divider_y), fill="#C2BDF1", width=2)
    text(66, divider_y + 20, "Grand total", 24, bold=True)
    text(449, divider_y + 18, _money(bill["roomCharge"] + food_total), 27, bold=True, color=PURPLE, anchor="rt")
    draw.rounded_rectangle((490, y, 915, y + 78 + food_row_height), radius=18, fill="#EDF0FE")
    text(511, y + 13, "Payment details", 23, bold=True)
    layout.pair(511, 895, y + 46, "Room payments", bill["roomPaid"])
    if has_food:
        layout.pair(511, 895, y + 77, "Food paid separately", bill["foodPaid"])
    balance_y = y + 89 + food_row_height
    draw.rounded_rectangle((490, balance_y, 915, balance_y + 72), radius=18, fill=MINT)
    text(511, balance_y + 22, "Balance payable", 22, bold=True, color=GREEN)
    balance = _money(bill["totalDue"])
    size = min(34, int(181 * 34 / _font(34, True).getlength(balance)))
    text(895, balance_y + 17 + (34 - size) // 2, balance, size, bold=True, color=GREEN, anchor="rt")


def render_booking_bill_image(bill: dict) -> bytes:
    rows = []
    for order in bill["foodOrders"]:
        if order["items"]:
            rows.extend((item["name"], item["quantity"], item["unitPrice"], item["amount"], order["payment"])
                        for item in order["items"])
        else:
            rows.append((order["description"], None, None, order["amount"], order["payment"]))
    has_food = bool(rows)
    show_review = bool(bill["foodReview"]) or any(row[-1] == "review" for row in rows)
    summary_y = 494
    if has_food:
        summary_y += 157 + len(rows) * 37 + 28 * (show_review + bool(bill["unassignedOrders"]))
    height = summary_y + (308 if has_food else 274)
    layout = _BillImage(height)
    _draw_header(layout, bill)
    layout.section(338, "Room charges", bill["roomCharge"], "room")
    nights = (date.fromisoformat(bill["checkOut"]) - date.fromisoformat(bill["checkIn"])).days
    room_label = bill["roomCategory"] or f"Room {bill['roomNumber']}"
    layout.pair(132, 883, 388, f"{room_label} · {nights} {'night' if nights == 1 else 'nights'}", bill["roomCharge"])
    layout.subtotal(423, "Room subtotal", bill["roomCharge"])
    if has_food:
        _draw_food(layout, 494, bill, rows, show_review=show_review)
    _draw_summary(layout, summary_y, bill, has_food=has_food)
    layout.wave(height - 58)
    layout.text(WIDTH // 2, height - 81, "Thank you for staying with us!", 23, bold=True, color=PURPLE, anchor="mt")
    out = BytesIO()
    layout.image.save(out, format="PNG", optimize=True)
    return out.getvalue()

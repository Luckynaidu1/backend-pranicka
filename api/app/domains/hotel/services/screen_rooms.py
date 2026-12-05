from __future__ import annotations

from typing import Any


def build_reception_rooms_screen_body(meta: dict, snapshot: dict) -> dict:
    guests = {g["id"]: g for g in snapshot["guests"]}
    bookings_by_room: dict[str, list] = {}
    for booking in snapshot["bookings"]:
        bookings_by_room.setdefault(booking["roomId"], []).append(booking)

    priority = {"checked_in": 0, "confirmed": 1, "pending": 2, "checked_out": 3, "cancelled": 4}

    def pick_primary(room_id: str):
        stays = [b for b in bookings_by_room.get(room_id, []) if b["status"] != "cancelled"]
        stays.sort(key=lambda b: (priority.get(b["status"], 9), b["checkIn"]))
        return stays[0] if stays else None

    rooms = []
    for room in snapshot["rooms"]:
        primary = pick_primary(room["id"])
        row = dict(room)
        if primary:
            guest = guests.get(primary["guestId"])
            if guest:
                row["guest"] = guest
        rooms.append(row)

    return {
        "meta": meta,
        "property": snapshot["property"],
        "categories": snapshot["categories"],
        "rooms": rooms,
        "bookings": snapshot["bookings"],
    }
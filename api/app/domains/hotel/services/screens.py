from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.models.hotel import HotelProperty
from app.domains.hotel.services.operations import get_hotel_operations_snapshot
from app.domains.hotel.services.screen_bookings import build_reception_bookings_screen_body
from app.domains.hotel.services.screen_date_filter import filter_bookings_for_range, filter_payments_for_range
from app.domains.hotel.services.screen_rooms import build_reception_rooms_screen_body

SCREEN_IDS = frozenset(
    {
        "reception-rooms",
        "housekeeping-rooms",
        "owner-rooms",
        "reception-dashboard",
        "owner-dashboard",
        "reception-messages",
        "reception-bookings",
        "reception-check-in",
        "reception-check-out",
        "reception-guests",
        "reception-reports",
    }
)


def get_hotel_screen_payload(
    db: Session,
    property: HotelProperty,
    screen_id: str,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    if screen_id not in SCREEN_IDS:
        raise ValueError(f"Unhandled screen: {screen_id}")
    snapshot = get_hotel_operations_snapshot(db, property)
    meta = {
        "screen": screen_id,
        "propertyId": snapshot["property"]["id"],
        "generatedAt": datetime.now(timezone.utc).isoformat(),
    }
    if screen_id in ("reception-rooms", "housekeeping-rooms", "owner-rooms"):
        return build_reception_rooms_screen_body(meta, snapshot)
    if screen_id == "reception-messages":
        return {
            "meta": meta,
            "property": snapshot["property"],
            "rooms": snapshot["rooms"],
            "bookings": snapshot["bookings"],
            "payments": snapshot["payments"],
            "notifications": snapshot["notifications"],
        }
    if screen_id in ("reception-dashboard", "owner-dashboard"):
        return {
            "meta": meta,
            "property": snapshot["property"],
            "rooms": snapshot["rooms"],
            "bookings": snapshot["bookings"],
            "payments": snapshot["payments"],
        }
    if screen_id == "reception-bookings":
        return build_reception_bookings_screen_body(meta, snapshot)
    if screen_id == "reception-check-in":
        return {
            "meta": meta,
            "property": snapshot["property"],
            "categories": snapshot["categories"],
            "rooms": snapshot["rooms"],
            "guests": snapshot["guests"],
            "bookings": snapshot["bookings"],
        }
    if screen_id == "reception-check-out":
        return {
            "meta": meta,
            "property": snapshot["property"],
            "rooms": snapshot["rooms"],
            "guests": snapshot["guests"],
            "bookings": [b for b in snapshot["bookings"] if b["status"] == "checked_in"],
        }
    if screen_id == "reception-guests":
        return {
            "meta": meta,
            "property": snapshot["property"],
            "categories": snapshot["categories"],
            "rooms": snapshot["rooms"],
            "guests": snapshot["guests"],
            "bookings": snapshot["bookings"],
        }
    if screen_id == "reception-reports":
        bookings = filter_bookings_for_range(snapshot["bookings"], date_from, date_to)
        payments = filter_payments_for_range(snapshot["payments"], bookings, date_from, date_to)
        report_meta = {**meta}
        if date_from and date_to:
            report_meta["dateFrom"] = date_from
            report_meta["dateTo"] = date_to
        return {
            "meta": report_meta,
            "property": snapshot["property"],
            "rooms": snapshot["rooms"],
            "bookings": bookings,
            "payments": payments,
        }
    return {
        "meta": meta,
        "property": snapshot["property"],
        "guests": snapshot["guests"],
        "bookings": snapshot["bookings"],
    }
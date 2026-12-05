from __future__ import annotations

from typing import Any, Mapping, Sequence


def _range_bounds(date_from: str | None, date_to: str | None) -> tuple[str, str] | None:
    if not date_from or not date_to:
        return None
    lo = date_from if date_from <= date_to else date_to
    hi = date_to if date_from <= date_to else date_from
    return lo, hi


def booking_overlaps_range(booking: Mapping[str, Any], lo: str, hi: str) -> bool:
    """Stay overlaps [lo, hi] (check-in inclusive, check-out exclusive night model)."""
    return booking["checkIn"] <= hi and booking["checkOut"] > lo


def filter_bookings_for_range(bookings: Sequence[Mapping[str, Any]], date_from: str | None, date_to: str | None) -> list[dict]:
    bounds = _range_bounds(date_from, date_to)
    if not bounds:
        return [dict(b) for b in bookings]
    lo, hi = bounds
    return [dict(b) for b in bookings if booking_overlaps_range(b, lo, hi)]


def filter_payments_for_range(
    payments: Sequence[Mapping[str, Any]],
    bookings: Sequence[Mapping[str, Any]],
    date_from: str | None,
    date_to: str | None,
) -> list[dict]:
    bounds = _range_bounds(date_from, date_to)
    if not bounds:
        return [dict(p) for p in payments]
    lo, hi = bounds
    booking_ids = {b["id"] for b in bookings}
    out: list[dict] = []
    for p in payments:
        paid_day = str(p.get("paidAt", ""))[:10]
        if lo <= paid_day <= hi or p.get("bookingId") in booking_ids:
            out.append(dict(p))
    return out
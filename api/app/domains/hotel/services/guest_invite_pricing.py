"""Server-side stay totals for guest invite / QR booking."""
from __future__ import annotations

import uuid
from typing import Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db.models.hotel import HotelGuestInvite, HotelRoom
from app.domains.hotel.services import operations as ops
from app.domains.hotel.services.guest_invite_db import find_property_and_room
from app.domains.hotel.services.guest_invite_offer import (
    enforce_invite_stay_dates,
    locked_guests_count,
    offer_from_json,
)
from app.domains.hotel.services.room_pricing import estimate_stay_total_inr


def _stay_dates_for_quote(
    invite: HotelGuestInvite, *, check_in: str | None = None, check_out: str | None = None
) -> tuple[str, str]:
    ci, co = enforce_invite_stay_dates(invite, check_in=check_in, check_out=check_out)
    if co <= ci:
        raise HTTPException(status_code=400, detail="Check-out must be after check-in (at least one night).")
    return ci, co


def quote_invite_stay_total_inr(
    db: Session,
    invite: HotelGuestInvite,
    *,
    guests_count: int,
    check_in: str | None = None,
    check_out: str | None = None,
) -> Tuple[float, HotelRoom, int]:
    if invite.invite_kind != "room_book":
        raise HTTPException(status_code=400, detail="Invite is not a room booking invite")
    located = find_property_and_room(db, invite.organization_id, invite.room_external_id)
    if not located:
        raise HTTPException(status_code=404, detail="Room not found")
    _prop, room = located
    ci, co = _stay_dates_for_quote(invite, check_in=check_in, check_out=check_out)
    nights = ops._nights(ci, co)
    guests = locked_guests_count(invite, int(guests_count or 1))
    offer = offer_from_json(getattr(invite, "offer_json", None))
    locked_total = offer.get("lockedTotalInr")
    if locked_total is not None:
        return float(locked_total), room, nights
    total_inr = estimate_stay_total_inr(room, ci, co, guests)
    return total_inr, room, nights


def quote_invite_stay_paise(
    db: Session,
    invite: HotelGuestInvite,
    *,
    guests_count: int,
    check_in: str | None = None,
    check_out: str | None = None,
) -> int:
    total_inr, _, _ = quote_invite_stay_total_inr(
        db, invite, guests_count=guests_count, check_in=check_in, check_out=check_out
    )
    return max(100, int(round(total_inr * 100)))
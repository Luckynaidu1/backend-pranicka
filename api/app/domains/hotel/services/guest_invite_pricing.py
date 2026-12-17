"""Server-side stay totals for guest invite / QR booking."""
from __future__ import annotations

import uuid
from typing import Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db.models.hotel import HotelGuestInvite, HotelRoom
from app.domains.hotel.services import operations as ops
from app.domains.hotel.services.guest_invite_db import find_property_and_room


def _stay_dates_for_quote(
    invite: HotelGuestInvite, *, check_in: str | None = None, check_out: str | None = None
) -> tuple[str, str]:
    ci = (check_in or invite.check_in.isoformat())[:10]
    co = (check_out or invite.check_out.isoformat())[:10]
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
    multiplier = 1.05 if int(guests_count) > 1 else 1.0
    total_inr = round(ops._money(room.base_price) * nights * multiplier, 2)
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
"""Locked stay offer on guest invites (dates/times/price set when staff sends WhatsApp link)."""
from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import HTTPException

from app.db.models.hotel import HotelGuestInvite

_DEFAULT_FROM = "14:00"
_DEFAULT_TO = "11:00"


def normalize_offer(raw: Any) -> dict[str, Any]:
    if not raw or not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    if raw.get("allotFromTime"):
        out["allotFromTime"] = str(raw["allotFromTime"])[:5]
    if raw.get("allotToTime"):
        out["allotToTime"] = str(raw["allotToTime"])[:5]
    if raw.get("lockedTotalInr") is not None:
        try:
            out["lockedTotalInr"] = round(float(raw["lockedTotalInr"]), 2)
        except (TypeError, ValueError):
            pass
    if raw.get("guestsCount") is not None:
        try:
            out["guestsCount"] = max(1, int(raw["guestsCount"]))
        except (TypeError, ValueError):
            pass
    return out


def offer_from_json(text: Optional[str]) -> dict[str, Any]:
    if not text or not str(text).strip():
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return normalize_offer(data)


def offer_to_json(offer: dict[str, Any]) -> Optional[str]:
    normalized = normalize_offer(offer)
    if not normalized:
        return None
    return json.dumps(normalized, ensure_ascii=False)


def invite_offer_api_fields(row: HotelGuestInvite) -> dict[str, Any]:
    offer = offer_from_json(getattr(row, "offer_json", None))
    fields: dict[str, Any] = {}
    if offer.get("allotFromTime"):
        fields["allotFromTime"] = offer["allotFromTime"]
    if offer.get("allotToTime"):
        fields["allotToTime"] = offer["allotToTime"]
    if "lockedTotalInr" in offer:
        fields["lockedTotalInr"] = offer["lockedTotalInr"]
    if offer.get("guestsCount"):
        fields["guestsCount"] = offer["guestsCount"]
    fields["stayLocked"] = bool(offer.get("lockedTotalInr") is not None or offer)
    return fields


def enforce_invite_stay_dates(
    invite: HotelGuestInvite,
    *,
    check_in: str | None,
    check_out: str | None,
) -> tuple[str, str]:
    ci = invite.check_in.isoformat()
    co = invite.check_out.isoformat()
    if check_in and to_stay_date(check_in) != ci:
        raise HTTPException(status_code=400, detail="Stay dates are fixed for this booking link.")
    if check_out and to_stay_date(check_out) != co:
        raise HTTPException(status_code=400, detail="Stay dates are fixed for this booking link.")
    return ci, co


def to_stay_date(value: str) -> str:
    return (value or "").strip()[:10]


def locked_guests_count(invite: HotelGuestInvite, requested: int) -> int:
    offer = offer_from_json(getattr(invite, "offer_json", None))
    locked = offer.get("guestsCount")
    if locked and int(requested) != int(locked):
        raise HTTPException(status_code=400, detail="Guest count is fixed for this booking link.")
    return max(1, int(requested or locked or 1))
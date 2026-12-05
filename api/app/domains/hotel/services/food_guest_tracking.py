"""Guest-facing order tracker payloads (kitchen status → timeline)."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.db.models.hotel import HotelFoodOrder
from app.domains.hotel.services import operations as ops
from app.domains.hotel.services.food_db import get_guest_order_for_session, order_to_api
from app.domains.hotel.services.food_qr_sessions import FoodGuestContext

DEFAULT_PREP_MINUTES = 20
_TRACKING_PHASE = str
_RAZORPAY_NOTE_RE = re.compile(r"Razorpay:\s*(\S+)", re.I)


def map_kitchen_status_to_tracking_phase(status: str) -> _TRACKING_PHASE:
    s = (status or "").lower()
    if s == "served":
        return "delivered"
    if s == "cancelled":
        return "delivered"
    if s == "preparing":
        return "preparing"
    return "confirmed"


def _coerce_guest_meta(row: HotelFoodOrder) -> dict[str, Any]:
    raw = getattr(row, "guest_meta", None)
    return raw if isinstance(raw, dict) else {}


def infer_payment_method(row: HotelFoodOrder, meta: dict[str, Any]) -> str:
    pm = (meta.get("paymentMethod") or "").strip().lower()
    if pm in ("upi", "card", "room"):
        return pm
    note = row.note or ""
    if _RAZORPAY_NOTE_RE.search(note):
        return "upi"
    return "room"


def _order_created_dt(row: HotelFoodOrder) -> datetime:
    if row.created_at:
        dt = row.created_at
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def compute_pickup_at(row: HotelFoodOrder, meta: dict[str, Any]) -> datetime:
    offset = meta.get("pickupOffsetMinutes")
    try:
        extra = int(offset) if offset is not None else 0
    except (TypeError, ValueError):
        extra = 0
    extra = max(0, min(extra, 60))
    return _order_created_dt(row) + timedelta(minutes=DEFAULT_PREP_MINUTES + extra)


def format_pickup_label_12h(dt: datetime) -> str:
    """Match hotel guest `formatGuestTime12h` (en-IN 12-hour clock)."""
    local = dt.astimezone() if dt.tzinfo else dt
    hour = local.hour % 12 or 12
    minute = local.minute
    suffix = "AM" if local.hour < 12 else "PM"
    return f"{hour}:{minute:02d} {suffix}"


def short_order_ref(order_id: str) -> str:
    text = (order_id or "").strip()
    if not text:
        return ""
    tail = text.split("-")[-1]
    return tail.upper() if len(tail) <= 8 else tail[-6:].upper()


def _api_items_to_guest_lines(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for idx, row in enumerate(items):
        name = str(row.get("name") or "").strip()
        qty = int(row.get("quantity") or 0)
        price = float(row.get("priceInr") or row.get("price") or 0)
        if not name or qty < 1:
            continue
        lines.append(
            {
                "rowId": f"line-{idx}",
                "name": name,
                "quantity": qty,
                "priceInr": price,
            }
        )
    return lines


def build_guest_order_track_payload(
    db: Session,
    ctx: FoodGuestContext,
    row: HotelFoodOrder,
) -> dict[str, Any]:
    meta = _coerce_guest_meta(row)
    api = order_to_api(row)
    items = _api_items_to_guest_lines(api["items"] if isinstance(api["items"], list) else [])
    subtotal = sum(line["quantity"] * line["priceInr"] for line in items)
    pickup_at = compute_pickup_at(row, meta)
    placed_at = _order_created_dt(row)
    phase = map_kitchen_status_to_tracking_phase(row.status)
    property_name: Optional[str] = None
    try:
        org_id = uuid.UUID(ctx.organization_id)
        prop = ops.resolve_property_for_org(db, org_id, ctx.property_external_id)
        if prop and prop.name:
            property_name = prop.name
    except (ValueError, TypeError):
        property_name = None

    return {
        "orderId": row.external_id,
        "status": row.status,
        "trackingPhase": phase,
        "totalInr": float(row.total_inr),
        "subtotalInr": round(subtotal, 2),
        "placedAt": placed_at.isoformat(),
        "pickupAt": pickup_at.isoformat(),
        "pickupAtLabel": format_pickup_label_12h(pickup_at),
        "items": items,
        "paymentMethod": infer_payment_method(row, meta),
        "propertyName": property_name,
        "roomNumber": row.room_number or ctx.room_number,
        "sessionCode": row.session_code,
        "shortOrderRef": short_order_ref(row.external_id),
        "kitchenStatus": row.status,
    }


def get_food_guest_order_track(
    db: Session,
    ctx: FoodGuestContext,
    order_id: Optional[str] = None,
) -> dict[str, Any]:
    row = get_guest_order_for_session(db, ctx.session_id, ctx.property_external_id, order_id)
    if not row:
        raise ValueError("Order not found for this session.")
    if row.session_id != ctx.session_id:
        raise ValueError("Order not found for this session.")
    return build_guest_order_track_payload(db, ctx, row)
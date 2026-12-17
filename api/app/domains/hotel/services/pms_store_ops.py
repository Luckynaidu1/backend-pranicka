"""Hotel PMS store & water tanker operations (visual tank audit, expenditure)."""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Mapping, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.domains.hotel.services.errors import HotelValidationError
from app.domains.hotel.services.operations import new_external_id
from app.db.models.hotel import (
    HotelPmsExpenditureLedger,
    HotelPmsInventoryItem,
    HotelPmsInventoryLedger,
    HotelPmsWaterTankerLog,
    HotelProperty,
)
from app.infrastructure.storage.s3 import decode_data_url, resolve_document_url_for_client, upload_id_proof_object

IST = ZoneInfo("Asia/Kolkata")
PHOTO_KEYS = (
    "tanker_photo_url",
    "vehicle_photo_url",
    "before_level_photo_url",
    "after_level_photo_url",
)
PHOTO_BODY_KEYS = {
    "tanker_photo_url": "tanker",
    "vehicle_photo_url": "vehicle",
    "before_level_photo_url": "before",
    "after_level_photo_url": "after",
}


def _money(v: Any) -> float:
    return float(v) if v is not None else 0.0


def _parse_move_occurred_at(body: Mapping[str, Any], fallback: datetime) -> datetime:
    raw = body.get("occurred_at") or body.get("activity_date") or body.get("activityDate")
    if raw is None:
        return fallback
    text = str(raw).strip()
    if not text:
        return fallback
    try:
        if len(text) <= 10:
            d = date.fromisoformat(text[:10])
            return datetime.combine(d, time(12, 0), tzinfo=IST).astimezone(timezone.utc)
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise HotelValidationError("occurred_at must be ISO date YYYY-MM-DD or datetime") from exc


_EXPENDITURE_LABEL_SUFFIXES = (" (Initial stock)", " (Restock)", " (Refill)")


def expenditure_item_display_name(item_label: str) -> str:
    """Strip legacy movement suffixes; group spend by catalog item name."""
    label = (item_label or "").strip()
    for suffix in _EXPENDITURE_LABEL_SUFFIXES:
        if label.endswith(suffix):
            return label[: -len(suffix)].strip()
    if label.startswith("Water Tanker"):
        return "Water tanker"
    return label


def _ledger_item_name(row: HotelPmsExpenditureLedger) -> str:
    stored = getattr(row, "item_name", None)
    if stored and str(stored).strip():
        return str(stored).strip()
    return expenditure_item_display_name(row.item_label)


def _photo_url_safe(stored: Optional[str]) -> Optional[str]:
    if not stored:
        return None
    try:
        return resolve_document_url_for_client(stored)
    except Exception:
        return stored


def _water_spend_between(db: Session, property_id: uuid.UUID, start: datetime, end: datetime) -> float:
    total = db.scalar(
        select(func.coalesce(func.sum(HotelPmsExpenditureLedger.total_amount), 0)).where(
            and_(
                HotelPmsExpenditureLedger.property_id == property_id,
                HotelPmsExpenditureLedger.department == "Water Supply",
                HotelPmsExpenditureLedger.occurred_at >= start,
                HotelPmsExpenditureLedger.occurred_at <= end,
            )
        )
    )
    return _money(total)


def _is_utility_ledger_row(row: HotelPmsExpenditureLedger) -> bool:
    return row.source_type in ("MANUAL_UTILITY", "MANUAL_EXPENSE") or row.department == "Utilities"


def _inventory_items_for_ledger(
    db: Session, rows: list[HotelPmsExpenditureLedger]
) -> dict[uuid.UUID, HotelPmsInventoryItem]:
    inv_ids = [
        r.source_ref_id
        for r in rows
        if r.source_ref_id and str(r.source_type or "").startswith("INVENTORY")
    ]
    if not inv_ids:
        return {}
    items = db.scalars(select(HotelPmsInventoryItem).where(HotelPmsInventoryItem.id.in_(inv_ids))).all()
    return {i.id: i for i in items}


def _expenditure_spend_buckets(
    rows: list[HotelPmsExpenditureLedger],
    inventory_by_id: dict[uuid.UUID, HotelPmsInventoryItem],
) -> dict[str, float]:
    """Split ledger rows into KPI buckets (disjoint; sums to total spend for those rows)."""
    water = linen = store = utilities = 0.0
    for r in rows:
        amt = _money(r.total_amount)
        if r.department == "Water Supply" or r.source_type == "WATER_TANKER":
            water += amt
            continue
        if _is_utility_ledger_row(r):
            utilities += amt
            continue
        if r.source_type == "LINEN_LAUNDRY":
            linen += amt
            continue
        if str(r.source_type or "").startswith("INVENTORY"):
            item = inventory_by_id.get(r.source_ref_id) if r.source_ref_id else None
            if item and item.section == "LINEN":
                linen += amt
            else:
                store += amt
            continue
        if r.department == "Linen & Laundry":
            linen += amt
        else:
            store += amt
    return {"water": water, "linen": linen, "store": store, "utilities": utilities}


def _persist_photo(property_external_id: str, slot: str, raw: str) -> Optional[str]:
    value = (raw or "").strip()
    if not value:
        return None  # photos are optional
    if value.startswith("http://") or value.startswith("https://") or value.startswith("s3://"):
        return value
    if value.startswith("data:"):
        try:
            payload, mime = decode_data_url(value)
        except ValueError as exc:
            raise HotelValidationError(f"Invalid photo data for {slot}") from exc
        ext = "jpg" if "jpeg" in mime or "jpg" in mime else "png" if "png" in mime else "bin"
        try:
            return upload_id_proof_object(
                property_external_id=property_external_id,
                guest_external_id=None,
                file_name=f"tanker-{slot}.{ext}",
                content_type=mime,
                payload=payload,
            )
        except Exception:
            return value
    raise HotelValidationError(f"Photo URL for {slot} must be https or data URL")


def _parse_arrival(value: str) -> datetime:
    raw = (value or "").strip()
    if not raw:
        raise HotelValidationError("arrival_time is required")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HotelValidationError("arrival_time must be ISO-8601 datetime") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(timezone.utc)


def _date_bounds_ist(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=IST).astimezone(timezone.utc)
    end = datetime.combine(day, time.max, tzinfo=IST).astimezone(timezone.utc)
    return start, end


def _as_utc_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _map_log_row(row: HotelPmsWaterTankerLog) -> dict:
    arrival_ist = row.arrival_at.astimezone(IST)
    today_ist = datetime.now(IST).date()
    log_day = arrival_ist.date()
    if log_day == today_ist:
        date_group = "Today"
    elif log_day == today_ist - timedelta(days=1):
        date_group = "Yesterday"
    else:
        date_group = arrival_ist.strftime("%d %b %Y")
    time_label = arrival_ist.strftime("%I:%M %p").lstrip("0")
    return {
        "id": row.external_id,
        "arrivalAt": row.arrival_at.isoformat(),
        "arrivalDate": log_day.isoformat(),
        "dateGroup": date_group,
        "time": time_label,
        "vendor": row.vendor_name,
        "vehicle": row.vehicle_number,
        "capacity": row.capacity_liters,
        "beforePct": float(row.before_pct),
        "afterPct": float(row.after_pct),
        "cost": _money(row.cost_amount),
        "verifiedBy": row.verified_by or "Supervisor",
        "netLitersAdded": row.net_liters_added,
        "isShortDelivery": row.is_short_delivery,
        "photos": {
            "tanker": _photo_url_safe(row.tanker_photo_url),
            "vehicle": _photo_url_safe(row.vehicle_photo_url),
            "before": _photo_url_safe(row.before_level_photo_url),
            "after": _photo_url_safe(row.after_level_photo_url),
        },
        "tankerPic": _photo_url_safe(row.tanker_photo_url),
        "vehiclePic": _photo_url_safe(row.vehicle_photo_url),
        "beforePic": _photo_url_safe(row.before_level_photo_url),
        "afterPic": _photo_url_safe(row.after_level_photo_url),
    }


def list_water_tankers(
    db: Session,
    property: HotelProperty,
    *,
    day: Optional[date] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    recent_days: int = 14,
    search: Optional[str] = None,
) -> dict:
    today_ist = datetime.now(IST).date()
    range_summary = False
    if date_from is not None and date_to is not None:
        if date_to < date_from:
            raise HotelValidationError("to date must be on or after from date")
        start = datetime.combine(date_from, time.min, tzinfo=IST).astimezone(timezone.utc)
        end = datetime.combine(date_to, time.max, tzinfo=IST).astimezone(timezone.utc)
        target_label = f"{date_from.isoformat()}..{date_to.isoformat()}"
        range_summary = True
    elif day is not None:
        start, end = _date_bounds_ist(day)
        target_label = day.isoformat()
        range_summary = True
    else:
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=max(1, recent_days))
        target_label = f"recent-{recent_days}d"

    rows = db.scalars(
        select(HotelPmsWaterTankerLog)
        .where(
            and_(
                HotelPmsWaterTankerLog.property_id == property.id,
                HotelPmsWaterTankerLog.arrival_at >= start,
                HotelPmsWaterTankerLog.arrival_at <= end,
            )
        )
        .order_by(HotelPmsWaterTankerLog.arrival_at.desc())
    ).all()

    today_start, today_end = _date_bounds_ist(today_ist)
    today_rows = [
        r
        for r in rows
        if today_start <= _as_utc_aware(r.arrival_at) <= today_end
    ]

    needle = (search or "").strip().lower()
    if needle:

        def _water_match(row: HotelPmsWaterTankerLog) -> bool:
            return needle in (row.vendor_name or "").lower() or needle in (row.vehicle_number or "").lower()

        rows = [r for r in rows if _water_match(r)]
        today_rows = [r for r in today_rows if _water_match(r)]

    logs = [_map_log_row(r) for r in rows]
    summary_rows = rows if range_summary else today_rows
    total_liters = sum(r.capacity_liters for r in summary_rows)
    total_cost = sum(_money(r.cost_amount) for r in summary_rows)
    latest_pct = float(summary_rows[0].after_pct) if summary_rows else (float(rows[0].after_pct) if rows else 0.0)
    return {
        "date": target_label,
        "from": date_from.isoformat() if date_from else None,
        "to": date_to.isoformat() if date_to else None,
        "summary": {
            "totalTankers": len(summary_rows),
            "totalLitersReceived": total_liters,
            "latestTankPct": latest_pct,
            "totalWaterCost": total_cost,
        },
        "logs": logs,
    }


def create_water_tanker(db: Session, property: HotelProperty, body: Mapping[str, Any]) -> dict:
    photos_in = body.get("photos") if isinstance(body.get("photos"), dict) else body
    if photos_in is None:
        photos_in = {}
    photo_urls: dict[str, Optional[str]] = {}
    for key in PHOTO_KEYS:
        short = PHOTO_BODY_KEYS[key]
        raw = None
        if isinstance(photos_in, dict):
            raw = photos_in.get(key) or photos_in.get(short)
        if not raw and isinstance(body, dict):
            raw = body.get(key)
        photo_urls[key] = _persist_photo(property.external_id, short, str(raw or ""))

    before = float(body["before_pct"])
    after = float(body["after_pct"])
    capacity = int(body["capacity_liters"])
    tank_cap = int(body.get("tank_cap_liters") or 40_000)
    if not (0 <= before < after <= 100):
        raise HotelValidationError("before_pct and after_pct must satisfy 0 <= before < after <= 100")
    if capacity <= 0 or tank_cap <= 0:
        raise HotelValidationError("capacity_liters and tank_cap_liters must be positive")

    expected_gain = (capacity / tank_cap) * 100.0
    actual_gain = after - before
    is_short = actual_gain < (expected_gain - 4.0)
    net_liters = int(round((actual_gain / 100.0) * tank_cap))

    arrival = _parse_arrival(str(body.get("arrival_time", "")))
    cost = _money(body.get("cost_amount", 0))
    vendor = str(body.get("vendor_name", "")).strip()
    vehicle = str(body.get("vehicle_number", "")).strip().upper()
    if not vendor or not vehicle:
        raise HotelValidationError("vendor_name and vehicle_number are required")

    ext_id = new_external_id("wt")
    row = HotelPmsWaterTankerLog(
        property_id=property.id,
        external_id=ext_id,
        arrival_at=arrival,
        vendor_name=vendor,
        vehicle_number=vehicle,
        capacity_liters=capacity,
        tank_cap_liters=tank_cap,
        before_pct=before,
        after_pct=after,
        expected_pct_gain=round(expected_gain, 3),
        actual_pct_gain=round(actual_gain, 3),
        net_liters_added=net_liters,
        is_short_delivery=is_short,
        cost_amount=cost,
        tanker_photo_url=photo_urls["tanker_photo_url"],
        vehicle_photo_url=photo_urls["vehicle_photo_url"],
        before_level_photo_url=photo_urls["before_level_photo_url"],
        after_level_photo_url=photo_urls["after_level_photo_url"],
        verified_by=str(body.get("verified_by") or "Supervisor")[:80],
    )
    ledger = HotelPmsExpenditureLedger(
        property_id=property.id,
        source_type="WATER_TANKER",
        occurred_at=arrival,
        item_label="Water tanker",
        item_name="Water tanker",
        department="Water Supply",
        quantity=1,
        unit_rate=cost,
        total_amount=cost,
    )
    try:
        db.add(row)
        db.flush()
        ledger.source_ref_id = row.id
        db.add(ledger)
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        raise
    out = _map_log_row(row)
    return {"log": out, "summary": list_water_tankers(db, property, day=arrival.astimezone(IST).date())["summary"]}


INVENTORY_SECTIONS = frozenset({"LINEN", "STORE"})
MOVE_ACTIONS = frozenset(
    {
        "ISSUE_TO_USE",
        "RETURN_TO_STORE",
        "SEND_TO_WASHING",
        "RECEIVE_FROM_WASHING",
        "MARK_DAMAGED",
        "RESTOCK_PURCHASE",
        "COMPLETE_FROM_USE",
        "COMPLETE_FROM_STORE",
        "REFILL_COMPLETED",
    }
)
BUCKETS = ("STORE", "IN_USE", "WASHING", "DAMAGED")

_LINEN_SEED: list[dict[str, Any]] = [
    {"external_id": "L1", "item_name": "King / Double Bedsheet (White Cotton)", "unit_cost": 650, "total": 260, "in_use": 112, "washing": 68, "store": 74, "damaged": 6, "reorder": 10},
    {"external_id": "L2", "item_name": "Single Bedsheet (White Satin Stripe)", "unit_cost": 420, "total": 180, "in_use": 76, "washing": 42, "store": 58, "damaged": 4, "reorder": 8},
    {"external_id": "L3", "item_name": "Pillow Covers (Standard Envelope)", "unit_cost": 110, "total": 360, "in_use": 184, "washing": 75, "store": 96, "damaged": 5, "reorder": 20},
    {"external_id": "L4", "item_name": "Bath Towels (Heavy Terry 550 GSM)", "unit_cost": 280, "total": 220, "in_use": 108, "washing": 40, "store": 69, "damaged": 3, "reorder": 15},
    {"external_id": "L5", "item_name": "Hand & Face Towels", "unit_cost": 95, "total": 130, "in_use": 60, "washing": 20, "store": 48, "damaged": 2, "reorder": 12},
]

_STORE_SEED: list[dict[str, Any]] = [
    {"external_id": "A1", "category": "Cleaning Tools", "item_name": "Soft Floor Broom (Phool Jhadu)", "unit": "Pcs", "unit_cost": 85, "total": 45, "in_use": 28, "store": 14, "damaged": 3, "reorder": 8},
    {"external_id": "A2", "category": "Outdoor / Corridor", "item_name": "Hard Coconut Broom (Nariyal Jhadu)", "unit": "Pcs", "unit_cost": 65, "total": 30, "in_use": 19, "store": 9, "damaged": 2, "reorder": 6},
    {"external_id": "A3", "category": "Floor Care", "item_name": "Chata / Rubber Floor Wiper (Heavy Duty)", "unit": "Pcs", "unit_cost": 180, "total": 38, "in_use": 26, "store": 4, "damaged": 8, "reorder": 8},
    {"external_id": "A4", "category": "Guest Bath Utensils", "item_name": "Bathroom Plastic Bucket (18 Ltr)", "unit": "Pcs", "unit_cost": 220, "total": 85, "in_use": 70, "store": 12, "damaged": 3, "reorder": 10},
    {"external_id": "A5", "category": "Guest Bath Utensils", "item_name": "Bathroom Plastic Jug / Mug (1.5 Ltr)", "unit": "Pcs", "unit_cost": 45, "total": 95, "in_use": 74, "store": 5, "damaged": 16, "reorder": 12},
    {"external_id": "A6", "category": "Floor Care", "item_name": "Microfiber Spin Mop & Bucket Set", "unit": "Sets", "unit_cost": 890, "total": 22, "in_use": 15, "store": 6, "damaged": 1, "reorder": 4},
    {"external_id": "A7", "category": "Waste Management", "item_name": "Pedal Dustbin (Room & Washroom)", "unit": "Pcs", "unit_cost": 310, "total": 145, "in_use": 136, "store": 7, "damaged": 2, "reorder": 6},
    {"external_id": "A8", "category": "Restaurant & F&B", "item_name": "20L Drinking Water Can (BIS Refill)", "unit": "Cans", "unit_cost": 40, "total": 40, "in_use": 22, "store": 16, "damaged": 2, "reorder": 10},
    {"external_id": "A9", "category": "Restaurant & F&B", "item_name": "Restaurant Table Napkin & Tissue Box", "unit": "Boxes", "unit_cost": 55, "total": 60, "in_use": 25, "store": 35, "damaged": 0, "reorder": 15},
]


def _int(v: Any) -> int:
    return int(v) if v is not None else 0


def _bucket_get(item: HotelPmsInventoryItem, bucket: str) -> int:
    if bucket == "STORE":
        return item.qty_in_store
    if bucket == "IN_USE":
        return item.qty_in_use
    if bucket == "WASHING":
        return item.qty_in_washing
    if bucket == "DAMAGED":
        return item.qty_damaged
    raise HotelValidationError(f"Invalid bucket: {bucket}")


def _bucket_set(item: HotelPmsInventoryItem, bucket: str, value: int) -> None:
    if bucket == "STORE":
        item.qty_in_store = value
    elif bucket == "IN_USE":
        item.qty_in_use = value
    elif bucket == "WASHING":
        item.qty_in_washing = value
    elif bucket == "DAMAGED":
        item.qty_damaged = value
    else:
        raise HotelValidationError(f"Invalid bucket: {bucket}")


def _sync_total_master(item: HotelPmsInventoryItem) -> None:
    item.total_master = item.qty_in_store + item.qty_in_use + item.qty_in_washing + item.qty_damaged


def _assert_invariant(item: HotelPmsInventoryItem) -> None:
    _sync_total_master(item)
    for field in ("qty_in_store", "qty_in_use", "qty_in_washing", "qty_damaged", "total_master"):
        if _int(getattr(item, field if field != "total_master" else field)) < 0:
            raise HotelValidationError("Stock quantities cannot be negative")


def _map_inventory_item(row: HotelPmsInventoryItem) -> dict:
    unit_cost = _money(row.unit_cost)
    total = row.total_master
    store = row.qty_in_store
    reorder = row.reorder_level
    stock_valuation = total * unit_cost
    damage_loss = row.qty_damaged * unit_cost
    is_low = store <= reorder
    completed = row.qty_in_washing if row.section == "STORE" else 0
    base = {
        "id": row.external_id,
        "name": row.item_name,
        "section": row.section,
        "category": row.category,
        "unit": row.unit,
        "unitCost": unit_cost,
        "total": total,
        "inUse": row.qty_in_use,
        "washing": row.qty_in_washing,
        "completed": completed,
        "store": store,
        "damaged": row.qty_damaged,
        "minStore": reorder,
        "reorderLevel": reorder,
        "stockValuation": stock_valuation,
        "damageLoss": damage_loss,
        "isLowStock": is_low,
    }
    return base


INVENTORY_ACTION_LABELS: dict[str, str] = {
    "INITIAL_ADD": "New item / opening stock",
    "ISSUE_TO_USE": "Issue to in-use",
    "RETURN_TO_STORE": "Return to store",
    "SEND_TO_WASHING": "Send to laundry",
    "RECEIVE_FROM_WASHING": "Receive from laundry",
    "MARK_DAMAGED": "Mark damaged",
    "RESTOCK_PURCHASE": "Purchase / restock",
    "STOCK_ADJUST": "Stock adjustment",
    "REFILL_COMPLETED": "Refill from completed",
    "COMPLETE_FROM_USE": "Mark empty (in-use)",
    "COMPLETE_FROM_STORE": "Mark empty (store)",
    "ITEM_REMOVED": "Item removed",
}


def _activity_text(row: HotelPmsInventoryLedger, item_name: str) -> str:
    q = row.quantity
    note = (row.note or "").strip()
    action = row.action_type
    expense = _money(row.total_expense)
    cost_suffix = f" — ₹{expense:,.0f}" if expense > 0 else ""
    if action == "ISSUE_TO_USE":
        msg = f"Issued {q} × {item_name} from Clean Store to in-use ({note or 'movement'})."
    elif action == "RETURN_TO_STORE":
        msg = f"Returned {q} × {item_name} to store ({note or 'movement'})."
    elif action == "SEND_TO_WASHING":
        msg = f"Sent {q} × {item_name} to Laundry ({note or 'movement'}){cost_suffix}."
    elif action == "RECEIVE_FROM_WASHING":
        msg = f"Received {q} × {item_name} clean from Laundry into store ({note or 'movement'}){cost_suffix}."
    elif action == "MARK_DAMAGED":
        msg = f"Marked {q} × {item_name} as damaged ({note or 'movement'})."
    elif action == "COMPLETE_FROM_USE":
        msg = f"Completed {q} × {item_name} from in-use ({note or 'empty / finished'})."
    elif action == "COMPLETE_FROM_STORE":
        msg = f"Logged {q} × {item_name} completed from filled store ({note or 'consumed'})."
    elif action == "REFILL_COMPLETED":
        msg = f"Refilled {q} × {item_name} from completed to filled (₹{_money(row.total_expense):,.0f})."
    elif action == "RESTOCK_PURCHASE":
        msg = f"Restocked {q} × {item_name} (₹{_money(row.total_expense):,.0f})."
    elif action == "INITIAL_ADD":
        msg = f"Added {q} × {item_name} to inventory (₹{_money(row.total_expense):,.0f})."
    elif action == "STOCK_ADJUST":
        msg = f"Adjusted stock for {item_name} ({note or 'manual edit'})."
    elif action == "ITEM_REMOVED":
        msg = f"Removed {item_name} from the catalog ({note or 'deleted'})."
    else:
        msg = f"{action} {q} × {item_name}"
    return msg


def _map_inventory_activity_row(leg: HotelPmsInventoryLedger, item_name: str) -> dict[str, Any]:
    expense = _money(leg.total_expense)
    return {
        "id": str(leg.id),
        "time": _format_activity_time(leg.created_at),
        "text": _activity_text(leg, item_name),
        "actionType": leg.action_type,
        "actionLabel": INVENTORY_ACTION_LABELS.get(leg.action_type, leg.action_type.replace("_", " ").title()),
        "itemName": item_name,
        "quantity": int(leg.quantity),
        "amount": expense if expense > 0 else None,
    }


def _fetch_section_inventory_activity(
    db: Session,
    property_id: uuid.UUID,
    section: str,
    *,
    activity_from: Optional[date],
    activity_to: Optional[date],
    activity_limit: int,
) -> list[dict[str, Any]]:
    q = (
        select(HotelPmsInventoryLedger, HotelPmsInventoryItem.item_name)
        .join(HotelPmsInventoryItem, HotelPmsInventoryLedger.item_id == HotelPmsInventoryItem.id)
        .where(
            and_(
                HotelPmsInventoryLedger.property_id == property_id,
                HotelPmsInventoryItem.section == section,
            )
        )
    )
    if activity_from is not None and activity_to is not None:
        if activity_to < activity_from:
            raise HotelValidationError("to date must be on or after from date")
        act_start = datetime.combine(activity_from, time.min, tzinfo=IST).astimezone(timezone.utc)
        act_end = datetime.combine(activity_to, time.max, tzinfo=IST).astimezone(timezone.utc)
        q = q.where(
            HotelPmsInventoryLedger.created_at >= act_start,
            HotelPmsInventoryLedger.created_at <= act_end,
        )
    limit = max(1, min(int(activity_limit), 500))
    rows = db.execute(q.order_by(HotelPmsInventoryLedger.created_at.desc()).limit(limit)).all()
    return [_map_inventory_activity_row(leg, name) for leg, name in rows]


def _format_activity_time(created_at: datetime) -> str:
    ist = created_at.astimezone(IST)
    today = datetime.now(IST).date()
    d = ist.date()
    time_label = ist.strftime("%I:%M %p").lstrip("0")
    if d == today:
        return f"Today, {time_label}"
    if d == today - timedelta(days=1):
        return f"Yesterday, {time_label}"
    return ist.strftime(f"%d %b %Y, {time_label}")


def seed_inventory_if_empty(db: Session, property: HotelProperty) -> None:
    existing = db.scalar(
        select(func.count())
        .select_from(HotelPmsInventoryItem)
        .where(HotelPmsInventoryItem.property_id == property.id)
    )
    if existing and int(existing) > 0:
        return
    now = datetime.now(timezone.utc)
    for seed in _LINEN_SEED:
        total = int(seed["total"])
        row = HotelPmsInventoryItem(
            property_id=property.id,
            external_id=str(seed["external_id"]),
            section="LINEN",
            category="Linen & Laundry",
            item_name=str(seed["item_name"]),
            unit="Pcs",
            unit_cost=seed["unit_cost"],
            qty_in_store=int(seed["store"]),
            qty_in_use=int(seed["in_use"]),
            qty_in_washing=int(seed["washing"]),
            qty_damaged=int(seed["damaged"]),
            total_master=total,
            reorder_level=int(seed["reorder"]),
        )
        db.add(row)
        db.flush()
        expense = total * float(seed["unit_cost"])
        db.add(
            HotelPmsInventoryLedger(
                property_id=property.id,
                item_id=row.id,
                action_type="INITIAL_ADD",
                quantity=total,
                unit_price=seed["unit_cost"],
                total_expense=expense,
                note="Opening stock",
            )
        )
    for seed in _STORE_SEED:
        total = int(seed["total"])
        row = HotelPmsInventoryItem(
            property_id=property.id,
            external_id=str(seed["external_id"]),
            section="STORE",
            category=str(seed["category"]),
            item_name=str(seed["item_name"]),
            unit=str(seed["unit"]),
            unit_cost=seed["unit_cost"],
            qty_in_store=int(seed["store"]),
            qty_in_use=int(seed["in_use"]),
            qty_in_washing=0,
            qty_damaged=int(seed["damaged"]),
            total_master=total,
            reorder_level=int(seed["reorder"]),
        )
        db.add(row)
        db.flush()
        expense = total * float(seed["unit_cost"])
        db.add(
            HotelPmsInventoryLedger(
                property_id=property.id,
                item_id=row.id,
                action_type="INITIAL_ADD",
                quantity=total,
                unit_price=seed["unit_cost"],
                total_expense=expense,
                note="Opening stock",
            )
        )
    db.commit()


def list_inventory_items(
    db: Session,
    property: HotelProperty,
    *,
    section: Optional[str] = None,
    search: Optional[str] = None,
    category: Optional[str] = None,
    activity_from: Optional[date] = None,
    activity_to: Optional[date] = None,
    include_activity: bool = False,
    activity_limit: int = 150,
) -> dict:
    q = select(HotelPmsInventoryItem).where(HotelPmsInventoryItem.property_id == property.id)
    sec = (section or "").strip().upper()
    if sec:
        if sec not in INVENTORY_SECTIONS:
            raise HotelValidationError("section must be LINEN or STORE")
        q = q.where(HotelPmsInventoryItem.section == sec)
    rows = db.scalars(q.order_by(HotelPmsInventoryItem.item_name.asc())).all()
    categories = sorted({(r.category or "").strip() for r in rows if (r.category or "").strip()}, key=str.lower)
    cat = (category or "").strip()
    if cat and cat.upper() != "ALL":
        rows = [r for r in rows if (r.category or "") == cat]
    needle = (search or "").strip().lower()
    if needle:
        rows = [
            r
            for r in rows
            if needle in r.item_name.lower()
            or needle in (r.category or "").lower()
            or needle in (r.unit or "").lower()
        ]
    items = [_map_inventory_item(r) for r in rows]
    totals = {
        "total": sum(i["total"] for i in items),
        "inUse": sum(i["inUse"] for i in items),
        "washing": sum(i["washing"] for i in items),
        "store": sum(i["store"] for i in items),
        "damaged": sum(i["damaged"] for i in items),
        "valuation": sum(i["stockValuation"] for i in items),
    }
    out: dict[str, Any] = {"items": items, "totals": totals, "categories": categories}
    if include_activity and sec in ("LINEN", "STORE"):
        out["activity"] = _fetch_section_inventory_activity(
            db,
            property.id,
            sec,
            activity_from=activity_from,
            activity_to=activity_to,
            activity_limit=activity_limit,
        )
    return out


def create_inventory_item(db: Session, property: HotelProperty, body: Mapping[str, Any]) -> dict:
    section = str(body.get("section", "")).strip().upper()
    if section not in INVENTORY_SECTIONS:
        raise HotelValidationError("section must be LINEN or STORE")
    name = str(body.get("item_name") or body.get("name") or "").strip()
    if not name:
        raise HotelValidationError("item_name is required")
    unit = str(body.get("unit") or "Pcs").strip()[:32]
    category = str(body.get("category") or ("Linen & Laundry" if section == "LINEN" else "General")).strip()[:120]
    unit_cost = _money(body.get("unit_cost", body.get("unitCost", 0)))
    if unit_cost < 0:
        raise HotelValidationError("unit_cost must be >= 0")
    qty_store = max(0, _int(body.get("qty_in_store", body.get("storeQty", 0))))
    qty_use = max(0, _int(body.get("qty_in_use", body.get("inUseQty", 0))))
    qty_wash = max(0, _int(body.get("qty_in_washing", 0))) if section == "LINEN" else 0
    qty_dmg = max(0, _int(body.get("qty_damaged", 0)))
    reorder = max(0, _int(body.get("reorder_level", body.get("minStore", 5))))
    total = qty_store + qty_use + qty_wash + qty_dmg
    if total <= 0:
        raise HotelValidationError("At least one quantity must be greater than zero")

    ext_id = new_external_id("inv")
    now = datetime.now(timezone.utc)
    row = HotelPmsInventoryItem(
        property_id=property.id,
        external_id=ext_id,
        section=section,
        category=category,
        item_name=name,
        unit=unit,
        unit_cost=unit_cost,
        qty_in_store=qty_store,
        qty_in_use=qty_use,
        qty_in_washing=qty_wash,
        qty_damaged=qty_dmg,
        total_master=total,
        reorder_level=reorder,
    )
    expense = total * unit_cost
    occurred_at = _parse_move_occurred_at(body, now)
    ledger = HotelPmsInventoryLedger(
        property_id=property.id,
        item_id=uuid.uuid4(),
        action_type="INITIAL_ADD",
        quantity=total,
        unit_price=unit_cost,
        total_expense=expense,
        note=str(body.get("note") or "Initial add"),
        created_at=occurred_at,
    )
    exp = HotelPmsExpenditureLedger(
        property_id=property.id,
        source_type="INVENTORY_INITIAL",
        occurred_at=occurred_at,
        item_label=name,
        item_name=name,
        department=category,
        quantity=total,
        unit_rate=unit_cost,
        total_amount=expense,
    )
    try:
        db.add(row)
        db.flush()
        ledger.item_id = row.id
        db.add(ledger)
        exp.source_ref_id = row.id
        db.add(exp)
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        raise
    return {"item": _map_inventory_item(row)}


def get_inventory_item(db: Session, property: HotelProperty, item_external_id: str) -> dict:
    row = db.scalars(
        select(HotelPmsInventoryItem).where(
            and_(
                HotelPmsInventoryItem.property_id == property.id,
                HotelPmsInventoryItem.external_id == item_external_id,
            )
        )
    ).first()
    if not row:
        raise HotelValidationError("Inventory item not found")
    return {"item": _map_inventory_item(row)}


def update_inventory_item(
    db: Session, property: HotelProperty, item_external_id: str, body: Mapping[str, Any]
) -> dict:
    try:
        item = _load_item_for_update(db, property, item_external_id)
        if body.get("item_name") is not None:
            name = str(body["item_name"]).strip()
            if not name:
                raise HotelValidationError("item_name cannot be empty")
            item.item_name = name[:200]
        if body.get("category") is not None:
            item.category = str(body["category"]).strip()[:120]
        if body.get("unit") is not None:
            item.unit = str(body["unit"]).strip()[:32] or "Pcs"
        if body.get("unit_cost") is not None or body.get("unitCost") is not None:
            cost = _money(body.get("unit_cost", body.get("unitCost")))
            if cost < 0:
                raise HotelValidationError("unit_cost must be >= 0")
            item.unit_cost = cost
        if body.get("reorder_level") is not None or body.get("minStore") is not None:
            item.reorder_level = max(0, _int(body.get("reorder_level", body.get("minStore", item.reorder_level))))

        bucket_touched = any(
            k in body
            for k in (
                "qty_in_store",
                "qty_in_use",
                "qty_in_washing",
                "qty_damaged",
                "store",
                "inUse",
                "washing",
                "damaged",
            )
        )
        if bucket_touched:
            new_store = max(0, _int(body.get("qty_in_store", body.get("store", item.qty_in_store))))
            new_use = max(0, _int(body.get("qty_in_use", body.get("inUse", item.qty_in_use))))
            new_wash = max(
                0, _int(body.get("qty_in_washing", body.get("washing", body.get("completed", item.qty_in_washing))))
            )
            new_dmg = max(0, _int(body.get("qty_damaged", body.get("damaged", item.qty_damaged))))
            new_total = new_store + new_use + new_wash + new_dmg
            if new_total <= 0:
                raise HotelValidationError("Total stock must be at least 1")
            prev = (item.qty_in_store, item.qty_in_use, item.qty_in_washing, item.qty_damaged)
            nxt = (new_store, new_use, new_wash, new_dmg)
            if prev != nxt:
                item.qty_in_store = new_store
                item.qty_in_use = new_use
                item.qty_in_washing = new_wash
                item.qty_damaged = new_dmg
                _assert_invariant(item)
                adjust_note = str(body.get("adjust_note") or "Manual bucket edit")[:500]
                db.add(
                    HotelPmsInventoryLedger(
                        property_id=property.id,
                        item_id=item.id,
                        action_type="STOCK_ADJUST",
                        quantity=max(1, new_total),
                        unit_price=_money(item.unit_cost),
                        total_expense=0,
                        note=adjust_note,
                    )
                )

        db.commit()
        db.refresh(item)
    except HotelValidationError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return {"item": _map_inventory_item(item)}


def delete_inventory_item(db: Session, property: HotelProperty, item_external_id: str) -> dict:
    try:
        item = _load_item_for_update(db, property, item_external_id)
        db.delete(item)
        db.commit()
    except HotelValidationError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return {"deleted": True, "id": item_external_id}


def _load_item_for_update(
    db: Session, property: HotelProperty, item_external_id: str
) -> HotelPmsInventoryItem:
    row = db.scalars(
        select(HotelPmsInventoryItem)
        .where(
            and_(
                HotelPmsInventoryItem.property_id == property.id,
                HotelPmsInventoryItem.external_id == item_external_id,
            )
        )
        .with_for_update()
    ).first()
    if not row:
        raise HotelValidationError("Inventory item not found")
    return row


def move_inventory_item(db: Session, property: HotelProperty, item_external_id: str, body: Mapping[str, Any]) -> dict:
    action = str(body.get("action_type") or body.get("action") or "").strip().upper()
    if action not in MOVE_ACTIONS:
        raise HotelValidationError(f"action_type must be one of {sorted(MOVE_ACTIONS)}")
    qty = _int(body.get("quantity", body.get("qty")))
    if qty <= 0:
        raise HotelValidationError("quantity must be positive")
    note = str(body.get("note") or "Movement")[:500]
    source_bucket = str(body.get("source_bucket") or "").strip().upper() or None

    occurred_at = _parse_move_occurred_at(body, datetime.now(timezone.utc))
    try:
        item = _load_item_for_update(db, property, item_external_id)
        from_b: Optional[str] = None
        to_b: Optional[str] = None
        expense = 0.0
        unit_price = _money(item.unit_cost)

        if action == "ISSUE_TO_USE":
            from_b, to_b = "STORE", "IN_USE"
        elif action == "RETURN_TO_STORE":
            from_b, to_b = "IN_USE", "STORE"
        elif action == "SEND_TO_WASHING":
            if item.section != "LINEN":
                raise HotelValidationError("SEND_TO_WASHING is linen-only")
            from_b, to_b = "IN_USE", "WASHING"
        elif action == "RECEIVE_FROM_WASHING":
            if item.section != "LINEN":
                raise HotelValidationError("RECEIVE_FROM_WASHING is linen-only")
            from_b, to_b = "WASHING", "STORE"
        elif action == "MARK_DAMAGED":
            if item.section == "STORE" and source_bucket == "ACTIVE":
                in_avail = _bucket_get(item, "IN_USE")
                store_avail = _bucket_get(item, "STORE")
                if in_avail + store_avail < qty:
                    raise HotelValidationError(
                        f"Only {in_avail + store_avail} active unit(s) available (in-use + filled)"
                    )
                take_use = min(in_avail, qty)
                take_store = qty - take_use
                if take_use:
                    _bucket_set(item, "IN_USE", in_avail - take_use)
                if take_store:
                    _bucket_set(item, "STORE", store_avail - take_store)
                _bucket_set(item, "DAMAGED", _bucket_get(item, "DAMAGED") + qty)
                _assert_invariant(item)
                leg = HotelPmsInventoryLedger(
                    property_id=property.id,
                    item_id=item.id,
                    action_type=action,
                    quantity=qty,
                    unit_price=unit_price,
                    total_expense=0,
                    note=note,
                    from_bucket="ACTIVE",
                    to_bucket="DAMAGED",
                    created_at=occurred_at,
                )
                db.add(leg)
                db.commit()
                db.refresh(item)
                return {"item": _map_inventory_item(item), "activity": _activity_text(leg, item.item_name)}
            from_b = source_bucket or ("STORE" if item.section == "LINEN" else "IN_USE")
            if from_b not in ("STORE", "IN_USE", "WASHING"):
                raise HotelValidationError("source_bucket must be STORE, IN_USE, or WASHING")
            to_b = "DAMAGED"
        elif action == "COMPLETE_FROM_USE":
            if item.section != "STORE":
                raise HotelValidationError("COMPLETE_FROM_USE is store inventory only")
            from_b, to_b = "IN_USE", "WASHING"
        elif action == "COMPLETE_FROM_STORE":
            if item.section != "STORE":
                raise HotelValidationError("COMPLETE_FROM_STORE is store inventory only")
            from_b, to_b = "STORE", "WASHING"
        elif action == "REFILL_COMPLETED":
            if item.section != "STORE":
                raise HotelValidationError("REFILL_COMPLETED is store inventory only")
            avail = _bucket_get(item, "WASHING")
            if avail < qty:
                raise HotelValidationError(f"Only {avail} completed/empty unit(s) available to refill")
            new_cost = body.get("unit_cost", body.get("unitCost"))
            if new_cost is not None and float(new_cost) >= 0:
                unit_price = float(new_cost)
            _bucket_set(item, "WASHING", avail - qty)
            _bucket_set(item, "STORE", _bucket_get(item, "STORE") + qty)
            expense = qty * unit_price
            _assert_invariant(item)
            leg = HotelPmsInventoryLedger(
                property_id=property.id,
                item_id=item.id,
                action_type=action,
                quantity=qty,
                unit_price=unit_price,
                total_expense=expense,
                note=note,
                from_bucket="WASHING",
                to_bucket="STORE",
                created_at=occurred_at,
            )
            db.add(leg)
            db.add(
                HotelPmsExpenditureLedger(
                    property_id=property.id,
                    source_type="INVENTORY_RESTOCK",
                    source_ref_id=item.id,
                    occurred_at=occurred_at,
                    item_label=item.item_name,
                    item_name=item.item_name,
                    department=item.category,
                    quantity=qty,
                    unit_rate=unit_price,
                    total_amount=expense,
                )
            )
            db.commit()
            db.refresh(item)
            return {"item": _map_inventory_item(item), "activity": _activity_text(leg, item.item_name)}
        elif action == "RESTOCK_PURCHASE":
            new_cost = body.get("unit_cost", body.get("unitCost"))
            if new_cost is not None and float(new_cost) >= 0:
                unit_price = float(new_cost)
                item.unit_cost = unit_price
            item.qty_in_store += qty
            item.total_master += qty
            expense = qty * unit_price
            _assert_invariant(item)
            leg = HotelPmsInventoryLedger(
                property_id=property.id,
                item_id=item.id,
                action_type=action,
                quantity=qty,
                unit_price=unit_price,
                total_expense=expense,
                note=note,
                to_bucket="STORE",
                created_at=occurred_at,
            )
            db.add(leg)
            db.add(
                HotelPmsExpenditureLedger(
                    property_id=property.id,
                    source_type="INVENTORY_RESTOCK",
                    source_ref_id=item.id,
                    occurred_at=occurred_at,
                    item_label=item.item_name,
                    item_name=item.item_name,
                    department=item.category,
                    quantity=qty,
                    unit_rate=unit_price,
                    total_amount=expense,
                )
            )
            db.commit()
            db.refresh(item)
            return {"item": _map_inventory_item(item), "activity": _activity_text(leg, item.item_name)}

        assert from_b and to_b
        available = _bucket_get(item, from_b)
        if available < qty:
            raise HotelValidationError(f"Only {available} available in {from_b.lower().replace('_', ' ')}")

        movement_expense = 0.0
        if action in ("SEND_TO_WASHING", "RECEIVE_FROM_WASHING"):
            movement_expense = _money(
                body.get("laundry_amount") or body.get("laundry_total") or body.get("total_amount")
            )
            if movement_expense > 0:
                unit_price = movement_expense / qty if qty else movement_expense

        _bucket_set(item, from_b, available - qty)
        _bucket_set(item, to_b, _bucket_get(item, to_b) + qty)
        _assert_invariant(item)

        leg = HotelPmsInventoryLedger(
            property_id=property.id,
            item_id=item.id,
            action_type=action,
            quantity=qty,
            unit_price=unit_price,
            total_expense=movement_expense,
            note=note,
            from_bucket=from_b,
            to_bucket=to_b,
            created_at=occurred_at,
        )
        db.add(leg)
        if movement_expense > 0 and action in ("SEND_TO_WASHING", "RECEIVE_FROM_WASHING"):
            db.add(
                HotelPmsExpenditureLedger(
                    property_id=property.id,
                    source_type="LINEN_LAUNDRY",
                    source_ref_id=item.id,
                    occurred_at=occurred_at,
                    item_label=f"{item.item_name} (Laundry)",
                    item_name=item.item_name,
                    department="Linen & Laundry",
                    quantity=qty,
                    unit_rate=unit_price,
                    total_amount=movement_expense,
                )
            )
        db.commit()
        db.refresh(item)
    except HotelValidationError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    return {"item": _map_inventory_item(item), "activity": _activity_text(leg, item.item_name)}


MANUAL_EXPENSE_CATALOG: dict[str, tuple[str, str, str]] = {
    "POWER_BILL": ("Power bill", "Utilities", "MANUAL_UTILITY"),
    "WATER_UTILITY": ("Water utility bill", "Utilities", "MANUAL_UTILITY"),
    "GAS_LPG": ("LPG / gas", "Utilities", "MANUAL_UTILITY"),
    "INTERNET": ("Internet / telecom", "Utilities", "MANUAL_UTILITY"),
    "OTHER": ("Operating expense", "General", "MANUAL_EXPENSE"),
}


def create_manual_expenditure(db: Session, property: HotelProperty, body: Mapping[str, Any]) -> dict:
    """Record manual operating spend (name, amount, date) on the expenditure ledger."""
    item_name = str(body.get("name") or body.get("title") or body.get("item_name") or "").strip()[:160]
    if not item_name:
        raise HotelValidationError("name is required")

    raw_type = str(body.get("expense_type") or body.get("category") or "OTHER").strip().upper()
    if raw_type not in MANUAL_EXPENSE_CATALOG:
        raw_type = "OTHER"
    _, department, source_type = MANUAL_EXPENSE_CATALOG[raw_type]

    amount = _money(body.get("amount") or body.get("price") or body.get("total_amount") or body.get("total"))
    if amount <= 0:
        raise HotelValidationError("amount must be greater than zero")

    occurred_at = _parse_move_occurred_at(body, datetime.now(timezone.utc))
    now = datetime.now(timezone.utc)

    row = HotelPmsExpenditureLedger(
        property_id=property.id,
        source_type=source_type,
        source_ref_id=None,
        occurred_at=occurred_at,
        item_label=item_name[:240],
        item_name=item_name,
        department=department,
        quantity=1,
        unit_rate=amount,
        total_amount=amount,
        note=None,
        created_at=now,
    )
    try:
        db.add(row)
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        raise

    return {
        "id": str(row.id),
        "time": _format_activity_time(row.occurred_at),
        "item": _ledger_item_name(row),
        "dept": row.department,
        "qty": float(row.quantity),
        "rate": _money(row.unit_rate),
        "total": _money(row.total_amount),
        "note": row.note,
        "expenseType": raw_type,
    }


def _compose_manual_note(
    note: str,
    *,
    vendor: str = "",
    billing_period: str = "",
    account_no: str = "",
) -> Optional[str]:
    parts: list[str] = []
    if vendor:
        parts.append(f"Vendor: {vendor}")
    if billing_period and billing_period not in note:
        parts.append(f"Period: {billing_period}")
    if account_no and account_no not in note:
        parts.append(f"Account: {account_no}")
    if note:
        parts.append(note)
    joined = " · ".join(parts).strip()
    return joined[:500] if joined else None


def delete_manual_expenditure(db: Session, property: HotelProperty, entry_id: str) -> dict:
    try:
        uid = uuid.UUID(str(entry_id).strip())
    except ValueError as exc:
        raise HotelValidationError("Invalid expenditure id") from exc
    row = db.scalars(
        select(HotelPmsExpenditureLedger).where(
            and_(
                HotelPmsExpenditureLedger.property_id == property.id,
                HotelPmsExpenditureLedger.id == uid,
            )
        )
    ).first()
    if not row:
        raise HotelValidationError("Expenditure entry not found")
    if row.source_type not in ("MANUAL_UTILITY", "MANUAL_EXPENSE"):
        raise HotelValidationError("Only manually recorded expenses can be deleted from this screen")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": entry_id}


def list_inventory_alerts(db: Session, property: HotelProperty) -> dict:
    rows = db.scalars(
        select(HotelPmsInventoryItem)
        .where(HotelPmsInventoryItem.property_id == property.id)
        .order_by(HotelPmsInventoryItem.item_name.asc())
    ).all()
    alerts = [_map_inventory_item(r) for r in rows if r.qty_in_store <= r.reorder_level]
    return {"count": len(alerts), "items": alerts}


def expenditure_summary(
    db: Session,
    property: HotelProperty,
    *,
    date_from: date,
    date_to: date,
    items: Optional[list[str]] = None,
) -> dict:
    if date_to < date_from:
        raise HotelValidationError("to date must be on or after from date")
    start = datetime.combine(date_from, time.min, tzinfo=IST).astimezone(timezone.utc)
    end = datetime.combine(date_to, time.max, tzinfo=IST).astimezone(timezone.utc)

    purchases = db.scalars(
        select(HotelPmsExpenditureLedger)
        .where(
            and_(
                HotelPmsExpenditureLedger.property_id == property.id,
                HotelPmsExpenditureLedger.occurred_at >= start,
                HotelPmsExpenditureLedger.occurred_at <= end,
            )
        )
        .order_by(HotelPmsExpenditureLedger.occurred_at.desc())
        .limit(500)
    ).all()

    filter_items = sorted({_ledger_item_name(r) for r in purchases}, key=str.lower)
    item_keys: list[str] = []
    for raw in items or []:
        k = expenditure_item_display_name((raw or "").strip())
        if k and k.upper() != "ALL" and k not in item_keys:
            item_keys.append(k)
    item_filter_on = len(item_keys) > 0
    if item_filter_on:
        allowed = set(item_keys)
        purchases = [r for r in purchases if _ledger_item_name(r) in allowed]

    period_purchases = sum(_money(r.total_amount) for r in purchases)
    inv_map = _inventory_items_for_ledger(db, purchases)
    buckets = _expenditure_spend_buckets(purchases, inv_map)
    water_spend = buckets["water"]
    linen_val = buckets["linen"]
    store_val = buckets["store"]
    utilities_spend = buckets["utilities"]
    grand = period_purchases
    txs = [
        {
            "id": str(r.id),
            "time": _format_activity_time(r.occurred_at),
            "item": _ledger_item_name(r),
            "dept": r.department,
            "qty": float(r.quantity),
            "rate": _money(r.unit_rate),
            "total": _money(r.total_amount),
            "note": (getattr(r, "note", None) or "") or None,
            "isManual": r.source_type in ("MANUAL_UTILITY", "MANUAL_EXPENSE"),
        }
        for r in purchases[:200]
    ]

    return {
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "waterTankersSpend": float(water_spend or 0),
        "linenMasterValuation": linen_val,
        "storeAssetsValuation": store_val,
        "utilitiesSpend": utilities_spend,
        "periodPurchasesTotal": period_purchases,
        "combinedTotal": grand,
        "transactions": txs,
        "filterItems": filter_items,
        "itemFilters": item_keys if item_filter_on else None,
        "itemFilter": item_keys[0] if len(item_keys) == 1 else None,
    }
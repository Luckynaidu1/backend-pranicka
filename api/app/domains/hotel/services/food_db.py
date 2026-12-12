"""Postgres persistence for food QR tokens, orders, and guest checkout state."""
from __future__ import annotations

import json
import re
import secrets
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.hotel import HotelFoodGuestCheckout, HotelFoodOrder, HotelFoodQrToken, HotelProperty

OrderStatus = Literal["placed", "preparing", "served", "cancelled"]

_DEMO_ROOM_ID = re.compile(r"^(blr|goa|mum)-r-", re.IGNORECASE)

_APP_ROOT = Path(__file__).resolve().parents[4]
_LEGACY_QR_FILE = _APP_ROOT / "var" / "local" / "hotel-food-qr-tokens.json"
_LEGACY_ORDERS_FILE = _APP_ROOT / "var" / "local" / "hotel-food-orders.json"

_legacy_import_started = False


def _parse_date_ymd(value: str) -> date:
    text = (value or "").strip()[:10]
    return date.fromisoformat(text)


def _parse_created_at(raw: str | datetime | None) -> Optional[datetime]:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    text = str(raw).strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def order_to_api(row: HotelFoodOrder) -> dict[str, Any]:
    created = row.created_at.isoformat() if row.created_at else ""
    return {
        "id": row.external_id,
        "organizationId": str(row.organization_id),
        "propertyExternalId": row.property_external_id,
        "sessionId": row.session_id,
        "sessionCode": row.session_code,
        "items": row.items if isinstance(row.items, list) else [],
        "note": row.note or "",
        "totalInr": float(row.total_inr),
        "status": row.status,
        "createdAt": created,
        "roomId": row.room_external_id,
        "roomNumber": row.room_number,
        "source": row.source or "guest",
        "saleName": row.sale_name,
        "placedBy": row.placed_by,
    }


def is_demo_kitchen_order_api(row: dict[str, Any]) -> bool:
    if (row.get("source") or "").lower() == "pos":
        return False
    room_id = (row.get("roomId") or "").strip()
    return bool(room_id and _DEMO_ROOM_ID.match(room_id))


def ensure_legacy_json_import(db: Session) -> None:
    global _legacy_import_started
    if _legacy_import_started:
        return
    _legacy_import_started = True

    existing = db.scalar(select(func.count()).select_from(HotelFoodOrder)) or 0
    if existing > 0:
        return

    if _LEGACY_QR_FILE.is_file():
        try:
            parsed = json.loads(_LEGACY_QR_FILE.read_text(encoding="utf-8"))
            if isinstance(parsed, list):
                for row in parsed:
                    if not isinstance(row, dict) or not row.get("token"):
                        continue
                    prop_ext = str(row.get("propertyExternalId") or "")
                    org_raw = row.get("organizationId")
                    try:
                        org_id = uuid.UUID(str(org_raw))
                    except (ValueError, TypeError):
                        continue
                    prop = db.scalars(
                        select(HotelProperty).where(
                            HotelProperty.organization_id == org_id,
                            HotelProperty.external_id == prop_ext,
                        ).limit(1)
                    ).first()
                    if not prop:
                        continue
                    token = str(row["token"])
                    if db.get(HotelFoodQrToken, token):
                        continue
                    db.add(
                        HotelFoodQrToken(
                            token=token,
                            organization_id=org_id,
                            property_id=prop.id,
                            property_external_id=prop_ext,
                            room_external_id=str(row.get("roomId") or ""),
                            room_number=(row.get("roomNumber") or None),
                            label=str(row.get("label") or "Room"),
                            active=bool(row.get("active", True)),
                            created_at=_parse_created_at(row.get("createdAt"))
                            or datetime.now(timezone.utc),
                        )
                    )
        except (OSError, json.JSONDecodeError, TypeError):
            pass

    if _LEGACY_ORDERS_FILE.is_file():
        try:
            parsed = json.loads(_LEGACY_ORDERS_FILE.read_text(encoding="utf-8"))
            if isinstance(parsed, list):
                for row in parsed:
                    if not isinstance(row, dict) or not row.get("id"):
                        continue
                    prop_ext = str(row.get("propertyExternalId") or "")
                    try:
                        org_id = uuid.UUID(str(row.get("organizationId")))
                    except (ValueError, TypeError):
                        continue
                    prop = db.scalars(
                        select(HotelProperty).where(
                            HotelProperty.organization_id == org_id,
                            HotelProperty.external_id == prop_ext,
                        ).limit(1)
                    ).first()
                    if not prop:
                        continue
                    ext_id = str(row["id"])
                    if db.get(HotelFoodOrder, ext_id):
                        continue
                    db.add(
                        HotelFoodOrder(
                            external_id=ext_id,
                            organization_id=org_id,
                            property_id=prop.id,
                            property_external_id=prop_ext,
                            session_id=str(row.get("sessionId") or ""),
                            session_code=str(row.get("sessionCode") or ""),
                            items=row.get("items") or [],
                            note=str(row.get("note") or ""),
                            total_inr=Decimal(str(row.get("totalInr") or 0)),
                            status=str(row.get("status") or "placed"),
                            created_at=_parse_created_at(row.get("createdAt"))
                            or datetime.now(timezone.utc),
                            room_external_id=row.get("roomId"),
                            room_number=row.get("roomNumber"),
                            source=str(row.get("source") or "guest"),
                            sale_name=row.get("saleName"),
                            placed_by=row.get("placedBy"),
                        )
                    )
        except (OSError, json.JSONDecodeError, TypeError):
            pass

    db.commit()


def resolve_property_row(
    db: Session, organization_id: uuid.UUID, property_external_id: str
) -> Optional[HotelProperty]:
    return db.scalars(
        select(HotelProperty).where(
            HotelProperty.organization_id == organization_id,
            HotelProperty.external_id == property_external_id,
        ).limit(1)
    ).first()


def upsert_qr_token(
    db: Session,
    *,
    organization_id: uuid.UUID,
    prop: HotelProperty,
    room_external_id: str,
    room_number: str,
    label: str,
    rotate: bool,
) -> dict[str, Any]:
    ensure_legacy_json_import(db)
    existing = db.scalars(
        select(HotelFoodQrToken).where(
            HotelFoodQrToken.organization_id == organization_id,
            HotelFoodQrToken.property_id == prop.id,
            HotelFoodQrToken.room_external_id == room_external_id,
            HotelFoodQrToken.active.is_(True),
        ).limit(1)
    ).first()
    if existing and not rotate:
        return {
            "qrToken": existing.token,
            "propertyId": prop.external_id,
            "roomId": room_external_id,
            "roomNumber": existing.room_number or room_number,
            "label": existing.label,
            "createdAt": existing.created_at.isoformat() if existing.created_at else "",
        }

    if existing and rotate:
        existing.active = False

    token = secrets.token_hex(8)
    row = HotelFoodQrToken(
        token=token,
        organization_id=organization_id,
        property_id=prop.id,
        property_external_id=prop.external_id,
        room_external_id=room_external_id,
        room_number=room_number,
        label=label,
        active=True,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "qrToken": row.token,
        "propertyId": prop.external_id,
        "roomId": room_external_id,
        "roomNumber": room_number,
        "label": row.label,
        "createdAt": row.created_at.isoformat() if row.created_at else "",
    }


def get_active_qr_token(db: Session, token: str) -> Optional[HotelFoodQrToken]:
    ensure_legacy_json_import(db)
    row = db.get(HotelFoodQrToken, token.strip())
    if not row or not row.active:
        return None
    return row


def insert_food_order(db: Session, order: HotelFoodOrder) -> dict[str, Any]:
    ensure_legacy_json_import(db)
    db.add(order)
    db.commit()
    db.refresh(order)
    return order_to_api(order)


def list_orders_for_session(db: Session, session_id: str, property_external_id: str) -> list[dict[str, Any]]:
    ensure_legacy_json_import(db)
    rows = db.scalars(
        select(HotelFoodOrder)
        .where(
            HotelFoodOrder.session_id == session_id,
            HotelFoodOrder.property_external_id == property_external_id,
        )
        .order_by(HotelFoodOrder.created_at.desc())
    ).all()
    return [order_to_api(r) for r in rows]


def get_guest_order_for_session(
    db: Session,
    session_id: str,
    property_external_id: str,
    order_id: Optional[str] = None,
) -> Optional[HotelFoodOrder]:
    ensure_legacy_json_import(db)
    stmt = select(HotelFoodOrder).where(
        HotelFoodOrder.session_id == session_id,
        HotelFoodOrder.property_external_id == property_external_id,
    )
    if order_id:
        stmt = stmt.where(HotelFoodOrder.external_id == order_id).limit(1)
    else:
        stmt = (
            stmt.where(HotelFoodOrder.status != "cancelled")
            .order_by(HotelFoodOrder.created_at.desc())
            .limit(1)
        )
    return db.scalar(stmt)


def list_kitchen_orders(
    db: Session,
    organization_id: uuid.UUID,
    property_external_id: str,
    property_id: uuid.UUID,
    *,
    include_legacy: bool,
) -> list[dict[str, Any]]:
    ensure_legacy_json_import(db)
    active = ("placed", "preparing")
    rows = db.scalars(
        select(HotelFoodOrder).where(
            HotelFoodOrder.property_id == property_id,
            HotelFoodOrder.status.in_(active),
        )
    ).all()
    out: list[dict[str, Any]] = []
    for row in rows:
        api = order_to_api(row)
        if not include_legacy and is_demo_kitchen_order_api(api):
            continue
        out.append(api)

    def sort_key(r: dict[str, Any]) -> tuple:
        st = r.get("status") or ""
        return (0 if st == "placed" else 1, r.get("createdAt") or "")

    out.sort(key=sort_key)
    return out


def list_order_reports(
    db: Session,
    organization_id: uuid.UUID,
    property_external_id: str,
    *,
    status: str | None,
    source: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
    include_demo: bool,
    scope: str | None,
) -> dict[str, Any]:
    ensure_legacy_json_import(db)
    rows = db.scalars(
        select(HotelFoodOrder).where(
            HotelFoodOrder.organization_id == organization_id,
            HotelFoodOrder.property_external_id == property_external_id,
        )
    ).all()

    status_filter = (status or "").strip().lower() or None
    source_filter = (source or "").strip().lower() or None
    scope_filter = (scope or "").strip().lower() or None

    filtered: list[dict[str, Any]] = []
    for row in rows:
        api = order_to_api(row)
        if not include_demo and is_demo_kitchen_order_api(api):
            continue
        st = (api.get("status") or "").lower()
        if scope_filter == "past" and st not in ("served", "cancelled"):
            continue
        if scope_filter == "active" and st not in ("placed", "preparing"):
            continue
        if status_filter and st != status_filter:
            continue
        src = (api.get("source") or "guest").lower()
        if source_filter and src != source_filter:
            continue
        created = _parse_created_at(api.get("createdAt"))
        if date_from and created and created < date_from:
            continue
        if date_to and created and created > date_to:
            continue
        filtered.append(api)

    filtered.sort(key=lambda r: r.get("createdAt") or "", reverse=True)
    total_inr = round(sum(float(r.get("totalInr") or 0) for r in filtered), 2)
    return {"orders": filtered, "summary": {"count": len(filtered), "totalInr": total_inr}}


def update_order_status(
    db: Session,
    order_id: str,
    organization_id: uuid.UUID,
    property_external_id: str,
    status: OrderStatus,
) -> dict[str, Any]:
    ensure_legacy_json_import(db)
    row = db.get(HotelFoodOrder, order_id)
    if not row or row.organization_id != organization_id or row.property_external_id != property_external_id:
        raise ValueError("Order not found")
    if status not in ("placed", "preparing", "served", "cancelled"):
        raise ValueError("Invalid status")
    row.status = status
    db.commit()
    db.refresh(row)
    return order_to_api(row)


def save_guest_checkout_cart(
    db: Session,
    *,
    session_id: str,
    organization_id: uuid.UUID,
    property_id: uuid.UUID,
    cart_items: list[dict[str, Any]],
    total_paise: int,
    razorpay_order_id: str,
) -> None:
    row = db.get(HotelFoodGuestCheckout, session_id)
    if row is None:
        row = HotelFoodGuestCheckout(
            session_id=session_id,
            organization_id=organization_id,
            property_id=property_id,
            cart_items=cart_items,
            total_paise=total_paise,
            razorpay_order_id=razorpay_order_id,
            payment_verified=False,
        )
        db.add(row)
    else:
        row.cart_items = cart_items
        row.total_paise = total_paise
        row.razorpay_order_id = razorpay_order_id
        row.payment_verified = False
        row.razorpay_payment_id = None
    db.commit()


def mark_checkout_payment_verified(
    db: Session,
    *,
    session_id: str | None = None,
    razorpay_order_id: str | None = None,
    razorpay_payment_id: str,
) -> bool:
    row: HotelFoodGuestCheckout | None = None
    if session_id:
        row = db.get(HotelFoodGuestCheckout, session_id.strip())
    if row is None and razorpay_order_id:
        row = db.scalars(
            select(HotelFoodGuestCheckout).where(
                HotelFoodGuestCheckout.razorpay_order_id == razorpay_order_id.strip()
            ).limit(1)
        ).first()
    if row is None:
        return False
    row.payment_verified = True
    row.razorpay_payment_id = razorpay_payment_id.strip()
    db.commit()
    return True


def consume_verified_checkout(db: Session, session_id: str) -> Optional[HotelFoodGuestCheckout]:
    return db.scalars(select(HotelFoodGuestCheckout).where(
        HotelFoodGuestCheckout.session_id == session_id,
        HotelFoodGuestCheckout.payment_verified.is_(True),
    ).with_for_update()).first()


def cart_items_match(stored: list, submitted: list[dict[str, Any]]) -> bool:
    def norm(items: list) -> list[tuple]:
        out: list[tuple] = []
        for raw in items:
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("name") or "").strip().lower()
            qty = int(raw.get("quantity") or 0)
            price = round(float(raw.get("priceInr") or raw.get("price") or 0), 2)
            if name and qty > 0 and price > 0:
                out.append((name, qty, price))
        return sorted(out)

    return norm(stored) == norm(submitted)

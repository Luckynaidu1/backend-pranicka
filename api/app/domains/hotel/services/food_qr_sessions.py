"""Food ordering QR tokens, guest sessions (JWT), and orders — persisted in Postgres."""
from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal, Optional

import jwt
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.crypto.payload_encryption import maybe_attach_payload_key
from app.db.models.hotel import HotelFoodOrder, HotelNotification
from app.domains.hotel.services import operations as ops
from app.domains.hotel.services import food_db
from app.domains.hotel.services.booking_bills import active_food_booking

FOOD_SESSION_TTL_SECONDS = 30 * 60
FOOD_GUEST_AUDIENCE = "hotel-food-guest"
FOOD_GUEST_ROLE = "food_guest"

OrderStatus = Literal["placed", "preparing", "served", "cancelled"]


def refresh_food_stores_from_disk() -> None:
    """Legacy no-op; import runs on first DB access via food_db."""


@dataclass
class FoodGuestContext:
    session_id: str
    organization_id: str
    property_external_id: str
    session_code: str
    qr_token: str
    room_id: Optional[str] = None
    room_number: Optional[str] = None
    booking_id: Optional[str] = None


def sign_food_guest_session(settings: Settings, ctx: FoodGuestContext) -> tuple[str, datetime]:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=FOOD_SESSION_TTL_SECONDS)
    payload: dict[str, Any] = {
        "sub": ctx.session_id,
        "org": ctx.organization_id,
        "role": FOOD_GUEST_ROLE,
        "product": "hotel",
        "iss": "platform-api",
        "aud": FOOD_GUEST_AUDIENCE,
        "iat": now,
        "exp": expires,
        "property": ctx.property_external_id,
        "sessionCode": ctx.session_code,
        "qrToken": ctx.qr_token,
    }
    if ctx.room_id:
        payload["room"] = ctx.room_id
    if ctx.room_number:
        payload["roomNumber"] = ctx.room_number
    if ctx.booking_id:
        payload["bookingId"] = ctx.booking_id
    token = jwt.encode(payload, settings.JWT_ACCESS_SECRET, algorithm="HS256")
    return token, expires


def parse_food_guest_session(settings: Settings, bearer: str) -> Optional[FoodGuestContext]:
    try:
        payload = jwt.decode(
            bearer,
            settings.JWT_ACCESS_SECRET,
            algorithms=["HS256"],
            audience=FOOD_GUEST_AUDIENCE,
            issuer="platform-api",
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        return None
    sub = payload.get("sub")
    org = payload.get("org")
    prop = payload.get("property")
    code = payload.get("sessionCode")
    qr = payload.get("qrToken")
    if not all(isinstance(x, str) for x in (sub, org, prop, code, qr)):
        return None
    room_id = payload.get("room")
    room_number = payload.get("roomNumber")
    booking_id = payload.get("bookingId")
    return FoodGuestContext(
        session_id=sub,
        organization_id=org,
        property_external_id=prop,
        session_code=code,
        qr_token=qr,
        room_id=str(room_id) if isinstance(room_id, str) and room_id else None,
        room_number=str(room_number) if isinstance(room_number, str) and room_number else None,
        booking_id=booking_id if isinstance(booking_id, str) else None,
    )


def ensure_food_qr_token(
    db: Session,
    organization_id: uuid.UUID,
    property_external_id: str,
    *,
    room_id: str,
    label: Optional[str] = None,
    rotate: bool = False,
) -> dict[str, Any]:
    prop = ops.resolve_property_for_org(db, organization_id, property_external_id)
    if not prop:
        raise ValueError("Property not found")
    room_external = str(room_id).strip()
    if not room_external:
        raise ValueError("roomId is required")
    room = ops._resolve_room(db, prop.id, room_external)
    if not room:
        raise ValueError("Room not found")
    default_label = f"Room {room.number}"
    return food_db.upsert_qr_token(
        db,
        organization_id=organization_id,
        prop=prop,
        room_external_id=room_external,
        room_number=room.number,
        label=(label or default_label).strip() or default_label,
        rotate=rotate,
    )


def create_food_session_from_qr(db: Session, settings: Settings, qr_token: str) -> dict[str, Any]:
    qr = food_db.get_active_qr_token(db, qr_token.strip())
    if not qr:
        raise ValueError("Invalid or inactive QR token")

    prop = ops.resolve_property_for_org(db, qr.organization_id, qr.property_external_id)
    if not prop:
        raise ValueError("Property not found")
    if not prop.food_service_enabled:
        raise ValueError("Food service is not enabled for this property")

    session_id = str(uuid.uuid4())
    session_code = secrets.token_hex(3).upper()
    ctx = FoodGuestContext(
        session_id=session_id,
        organization_id=str(qr.organization_id),
        property_external_id=qr.property_external_id,
        session_code=session_code,
        qr_token=qr.token,
        room_id=qr.room_external_id,
        room_number=qr.room_number,
        booking_id=active_food_booking(db, prop, qr.room_external_id, qr.room_number),
    )
    session_token, expires = sign_food_guest_session(settings, ctx)
    return maybe_attach_payload_key(
        settings,
        {
            "sessionToken": session_token,
            "sessionCode": session_code,
            "expiresAt": expires.isoformat(),
            "expiresIn": FOOD_SESSION_TTL_SECONDS,
            "propertyId": qr.property_external_id,
            "propertyName": prop.name,
            "roomId": qr.room_external_id,
            "roomNumber": qr.room_number,
            "label": qr.label,
        },
        sub=session_id,
        org=str(qr.organization_id),
        product="hotel",
        audience="hotel-food-guest",
    )


def food_guest_session_info(ctx: FoodGuestContext) -> dict[str, Any]:
    return {
        "sessionId": ctx.session_id,
        "sessionCode": ctx.session_code,
        "propertyId": ctx.property_external_id,
        "qrToken": ctx.qr_token,
        "roomId": ctx.room_id,
        "roomNumber": ctx.room_number,
        "expiresIn": FOOD_SESSION_TTL_SECONDS,
    }


def food_guest_session_info_enriched(db: Session, ctx: FoodGuestContext) -> dict[str, Any]:
    info = food_guest_session_info(ctx)
    try:
        org_id = uuid.UUID(ctx.organization_id)
    except (ValueError, TypeError):
        org_id = None
    if org_id is not None:
        prop = ops.resolve_property_for_org(db, org_id, ctx.property_external_id)
        if prop and prop.name:
            info["propertyName"] = prop.name
    return info


def list_food_orders_for_session(db: Session, ctx: FoodGuestContext) -> list[dict[str, Any]]:
    return food_db.list_orders_for_session(db, ctx.session_id, ctx.property_external_id)


def _normalize_order_lines(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], float]:
    if not items:
        raise ValueError("At least one item required")
    total = 0.0
    normalized: list[dict[str, Any]] = []
    for row in items:
        name = str(row.get("name") or "").strip()
        qty = int(row.get("quantity") or 0)
        price = float(row.get("priceInr") or row.get("price") or 0)
        if not name or qty < 1 or price <= 0:
            raise ValueError("Invalid order line")
        line_total = qty * price
        total += line_total
        normalized.append({"name": name, "quantity": qty, "priceInr": price, "lineTotalInr": line_total})
    return normalized, round(total, 2)


def place_food_pos_order(
    db: Session,
    organization_id: str,
    property_external_id: str,
    *,
    items: list[dict[str, Any]],
    note: str = "",
    sale_name: str,
    room_number: Optional[str] = None,
    placed_by: Optional[str] = None,
) -> dict[str, Any]:
    normalized, total = _normalize_order_lines(items)
    name = (sale_name or "").strip()
    if not name:
        raise ValueError("Sale name is required for POS orders")

    org_uuid = uuid.UUID(str(organization_id))
    prop = food_db.resolve_property_row(db, org_uuid, property_external_id)
    if not prop:
        raise ValueError("Property not found")

    order_id = f"fo-{secrets.token_hex(6)}"
    booking_id = active_food_booking(db, prop, None, (room_number or "").strip())
    order = HotelFoodOrder(
        external_id=order_id,
        organization_id=org_uuid,
        property_id=prop.id,
        property_external_id=property_external_id,
        session_id=f"pos-{uuid.uuid4()}",
        session_code="POS",
        items=normalized,
        note=(note or "").strip(),
        total_inr=Decimal(str(total)),
        status="placed",
        room_number=(room_number or "").strip() or None,
        source="pos",
        sale_name=name,
        placed_by=(placed_by or "").strip() or None,
        guest_meta={"bookingId": booking_id, "billPayment": "review"},
    )
    api = food_db.insert_food_order(db, order)
    return {
        "orderId": api["id"],
        "status": api["status"],
        "totalInr": api["totalInr"],
        "sessionCode": api["sessionCode"],
        "saleName": api.get("saleName"),
        "roomNumber": api.get("roomNumber"),
        "source": "pos",
        "createdAt": api.get("createdAt"),
    }


def list_kitchen_food_orders(
    db: Session,
    organization_id: str,
    property_external_id: str,
    *,
    include_legacy: bool = False,
) -> list[dict[str, Any]]:
    org_uuid = uuid.UUID(str(organization_id))
    return food_db.list_kitchen_orders(
        db, org_uuid, property_external_id, include_legacy=include_legacy
    )


def list_food_order_reports(
    db: Session,
    organization_id: str,
    property_external_id: str,
    *,
    status: str | None = None,
    source: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    include_demo: bool = False,
    scope: str | None = None,
) -> dict[str, Any]:
    org_uuid = uuid.UUID(str(organization_id))
    return food_db.list_order_reports(
        db,
        org_uuid,
        property_external_id,
        status=status,
        source=source,
        date_from=date_from,
        date_to=date_to,
        include_demo=include_demo,
        scope=scope,
    )


def update_food_order_status(
    db: Session,
    order_id: str,
    organization_id: str,
    property_external_id: str,
    status: OrderStatus,
) -> dict[str, Any]:
    org_uuid = uuid.UUID(str(organization_id))
    return food_db.update_order_status(db, order_id, org_uuid, property_external_id, status)


def mark_food_session_payment_verified(
    db: Session, session_id: str, razorpay_payment_id: str
) -> None:
    food_db.mark_checkout_payment_verified(
        db, session_id=session_id, razorpay_payment_id=razorpay_payment_id
    )


def prepare_guest_checkout_for_razorpay(
    db: Session,
    ctx: FoodGuestContext,
    items: list[dict[str, Any]],
) -> tuple[int, list[dict[str, Any]], uuid.UUID]:
    normalized, total_inr = _normalize_order_lines(items)
    amount_paise = max(100, int(round(total_inr * 100)))
    org_uuid = uuid.UUID(ctx.organization_id)
    prop = food_db.resolve_property_row(db, org_uuid, ctx.property_external_id)
    if not prop:
        raise ValueError("Property not found")
    return amount_paise, normalized, prop.id


def store_guest_razorpay_checkout(
    db: Session,
    ctx: FoodGuestContext,
    property_id: uuid.UUID,
    cart_items: list[dict[str, Any]],
    total_paise: int,
    razorpay_order_id: str,
) -> None:
    org_uuid = uuid.UUID(ctx.organization_id)
    food_db.save_guest_checkout_cart(
        db,
        session_id=ctx.session_id,
        organization_id=org_uuid,
        property_id=property_id,
        cart_items=cart_items,
        total_paise=total_paise,
        razorpay_order_id=razorpay_order_id,
    )


def _razorpay_required(settings: Settings) -> bool:
    key_id = (settings.RAZORPAY_KEY_ID or "").strip()
    key_secret = (settings.RAZORPAY_KEY_SECRET or "").strip()
    return settings.is_production and bool(key_id and key_secret)


def place_food_guest_order(
    db: Session,
    ctx: FoodGuestContext,
    items: list[dict[str, Any]],
    note: str = "",
    *,
    settings: Optional[Settings] = None,
    guest_meta: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    normalized, total = _normalize_order_lines(items)
    org_uuid = uuid.UUID(ctx.organization_id)
    prop = food_db.resolve_property_row(db, org_uuid, ctx.property_external_id)
    if not prop:
        raise ValueError("Property not found")

    order_id = f"fo-{secrets.token_hex(6)}"
    meta = dict(guest_meta) if isinstance(guest_meta, dict) else {}
    current_booking_id = active_food_booking(db, prop, ctx.room_id, ctx.room_number)
    meta["bookingId"] = ctx.booking_id if ctx.booking_id == current_booking_id else None
    meta["billPayment"] = "review"
    if meta.get("paymentMethod") == "room":
        if not meta["bookingId"]:
            raise ValueError("Scan the room QR again to charge an active stay, or choose online payment.")
        meta["billPayment"] = "room"
    else:
        food_db.ensure_legacy_json_import(db)
        checkout = food_db.consume_verified_checkout(db, ctx.session_id)
        if checkout and checkout.property_id == prop.id:
            if not food_db.cart_items_match(checkout.cart_items if isinstance(checkout.cart_items, list) else [], items):
                raise ValueError("Order items do not match paid cart.")
            if checkout.total_paise != Decimal(str(total)) * 100:
                raise ValueError("Order total does not match the verified payment.")
            checkout.payment_verified = False
            meta["billPayment"] = "paid"
        elif settings and _razorpay_required(settings):
            raise ValueError("Complete payment before placing this order.")
    order = HotelFoodOrder(
        external_id=order_id,
        organization_id=org_uuid,
        property_id=prop.id,
        property_external_id=ctx.property_external_id,
        session_id=ctx.session_id,
        session_code=ctx.session_code,
        items=normalized,
        note=(note or "").strip(),
        total_inr=Decimal(str(total)),
        status="placed",
        room_external_id=ctx.room_id,
        room_number=ctx.room_number,
        source="guest",
        sale_name=ctx.room_number and f"Room {ctx.room_number}" or ctx.session_code,
        guest_meta=meta,
    )
    api = food_db.insert_food_order(db, order)
    return {
        "orderId": api["id"],
        "status": api["status"],
        "totalInr": api["totalInr"],
        "sessionCode": ctx.session_code,
        "roomNumber": ctx.room_number,
        "createdAt": api.get("createdAt"),
    }


def submit_food_guest_room_query(db: Session, ctx: FoodGuestContext, message: str) -> dict[str, Any]:
    text = (message or "").strip()
    if len(text) < 3:
        raise ValueError("Please describe your issue (at least 3 characters)")
    if len(text) > 2000:
        raise ValueError("Message is too long")
    try:
        org_id = uuid.UUID(ctx.organization_id)
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid session") from exc
    prop = ops.resolve_property_for_org(db, org_id, ctx.property_external_id)
    if not prop:
        raise ValueError("Property not found")
    room_label = f"Room {ctx.room_number}" if ctx.room_number else (ctx.room_id or "Room")
    title = f"Guest query — {room_label}"
    external_id = ops.new_external_id("n")
    row = HotelNotification(
        property_id=prop.id,
        external_id=external_id,
        title=title,
        body=text,
        read=False,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    created = row.created_at.isoformat() if row.created_at else datetime.now(timezone.utc).isoformat()
    return {"notificationId": external_id, "title": title, "createdAt": created}
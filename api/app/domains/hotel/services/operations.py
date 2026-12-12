"""Hotel domain operations — Python port of hotel-operations-service.ts."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Mapping, Optional

from sqlalchemy import String, and_, cast, delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domains.hotel.services.errors import HotelConflictError, HotelNotFoundError, HotelValidationError
from app.domains.hotel.services.owner_notify_store import (
    owner_notify_by_property_ids,
    owner_notify_for_property,
    upsert_owner_notify,
)
from app.domains.hotel.services.id_proof import persist_guest_id_proof_to_s3, validate_guest_id_proof_document
from app.infrastructure.storage.s3 import (
    decode_data_url,
    get_s3_object_bytes,
    is_s3_document_ref,
    resolve_document_url_for_client,
)
from app.db.models.hotel import (
    HotelBooking,
    HotelCheckoutPhoto,
    HotelGuest,
    HotelHousekeepingTask,
    HotelNotification,
    HotelPayment,
    HotelProperty,
    HotelReservation,
    HotelRoom,
    HotelRoomCategory,
)

ACTIVE_BOOKING = ("pending", "confirmed", "checked_in")
BOOKABLE_ROOM = ("available", "inspection")
UNASSIGNED_HK = "unassigned"


def _money(v: Any) -> float:
    return float(v) if v is not None else 0.0


def _iso_date(v: Any) -> str:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return str(v)[:10]


def _iso_dt(v: Optional[datetime]) -> Optional[str]:
    return v.isoformat() if v else None


def new_external_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _require_room_number(value: Any) -> str:
    number = str(value or "").strip()
    if not number:
        raise HotelValidationError("Room number is required")
    return number


def _nights(check_in: str, check_out: str) -> int:
    a = datetime.fromisoformat(f"{check_in[:10]}T12:00:00")
    b = datetime.fromisoformat(f"{check_out[:10]}T12:00:00")
    return max(1, int((b - a).total_seconds() // 86400))


def list_hotel_properties(db: Session, organization_id: uuid.UUID) -> list[dict]:
    rows = db.scalars(
        select(HotelProperty).where(HotelProperty.organization_id == organization_id)
    ).all()
    notify_map = owner_notify_by_property_ids(db, [r.id for r in rows])
    return [_map_property(r, notify_map.get(r.id, ("", ""))) for r in rows]


def _branch_meta(external_id: str) -> tuple[int, str]:
    known: dict[str, tuple[int, str]] = {
        "hotel-bengaluru": (1, "BLR"),
        "hotel-goa": (2, "GOA"),
        "hotel-mumbai": (3, "MUM"),
    }
    if external_id in known:
        return known[external_id]
    slug = external_id.removeprefix("hotel-").split("-")[0][:6].upper() or "PRP"
    return (0, slug)


def _map_property(row: HotelProperty, notify: tuple[str, str] = ("", "")) -> dict:
    primary, secondary = notify
    branch_number, branch_code = _branch_meta(row.external_id)
    return {
        "id": row.external_id,
        "organizationId": str(row.organization_id),
        "externalId": row.external_id,
        "name": row.name,
        "city": row.city,
        "address": row.address,
        "foodServiceEnabled": row.food_service_enabled,
        "ownerNotifyWhatsappPrimary": primary,
        "ownerNotifyWhatsappSecondary": secondary,
        "branchNumber": branch_number,
        "branchCode": branch_code,
    }


def resolve_property_for_org(
    db: Session, organization_id: uuid.UUID, property_external_id: str
) -> Optional[HotelProperty]:
    return db.scalars(
        select(HotelProperty).where(
            and_(
                HotelProperty.organization_id == organization_id,
                HotelProperty.external_id == property_external_id,
            )
        )
    ).first()


def create_hotel_property(db: Session, organization_id: uuid.UUID, body: Mapping[str, Any]) -> dict:
    row = HotelProperty(
        organization_id=organization_id,
        external_id=body["externalId"],
        name=body["name"],
        city=body.get("city"),
        address=body.get("address"),
        food_service_enabled=bool(body.get("foodServiceEnabled", False)),
    )
    try:
        db.add(row)
        db.commit()
        db.refresh(row)
    except IntegrityError as exc:
        db.rollback()
        raise HotelConflictError("Property externalId already exists for this organization") from exc
    notify = owner_notify_for_property(db, row.id)
    return _map_property(row, notify)


def update_hotel_property_settings(db: Session, property: HotelProperty, body: Mapping[str, Any]) -> dict:
    if "name" in body and body["name"] is not None:
        name = str(body["name"]).strip()
        if name:
            property.name = name
    if "city" in body:
        property.city = (str(body["city"]).strip() if body.get("city") else None) or None
    if "address" in body:
        property.address = (str(body["address"]).strip() if body.get("address") else None) or None
    if "foodServiceEnabled" in body and body["foodServiceEnabled"] is not None:
        property.food_service_enabled = bool(body["foodServiceEnabled"])
    notify = owner_notify_for_property(db, property.id)
    if "ownerNotifyWhatsappPrimary" in body or "ownerNotifyWhatsappSecondary" in body:
        notify = upsert_owner_notify(db, property.id, body=body)
    property.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(property)
    return _map_property(property, notify)


def _load_maps(db: Session, property_uuid: uuid.UUID):
    categories = db.scalars(select(HotelRoomCategory).where(HotelRoomCategory.property_id == property_uuid)).all()
    rooms = db.scalars(select(HotelRoom).where(HotelRoom.property_id == property_uuid)).all()
    guests = db.scalars(select(HotelGuest).where(HotelGuest.property_id == property_uuid)).all()
    bookings = db.scalars(select(HotelBooking).where(HotelBooking.property_id == property_uuid)).all()
    cat_by_uuid = {c.id: c for c in categories}
    cat_by_ext = {c.external_id: c for c in categories}
    room_by_uuid = {r.id: r for r in rooms}
    room_by_ext = {r.external_id: r for r in rooms}
    guest_by_uuid = {g.id: g for g in guests}
    guest_by_ext = {g.external_id: g for g in guests}
    booking_by_uuid = {b.id: b for b in bookings}
    return (
        categories,
        rooms,
        guests,
        bookings,
        cat_by_uuid,
        cat_by_ext,
        room_by_uuid,
        room_by_ext,
        guest_by_uuid,
        guest_by_ext,
        booking_by_uuid,
    )


def get_hotel_operations_snapshot(db: Session, property: HotelProperty) -> dict:
    hotel_id = property.external_id
    (
        categories,
        rooms,
        guests,
        bookings,
        cat_by_uuid,
        _cat_by_ext,
        room_by_uuid,
        _room_by_ext,
        guest_by_uuid,
        _guest_by_ext,
        booking_by_uuid,
    ) = _load_maps(db, property.id)
    payments = db.scalars(select(HotelPayment).where(HotelPayment.property_id == property.id)).all()
    tasks = db.scalars(select(HotelHousekeepingTask).where(HotelHousekeepingTask.property_id == property.id)).all()
    notifications = db.scalars(select(HotelNotification).where(HotelNotification.property_id == property.id)).all()
    reservations = db.scalars(select(HotelReservation).where(HotelReservation.property_id == property.id)).all()
    reservation_by_uuid = {r.id: r for r in reservations}

    notify = owner_notify_for_property(db, property.id)
    return {
        "property": _map_property(property, notify),
        "categories": [
            {
                "id": c.external_id,
                "name": c.name,
                "description": c.description,
                "basePrice": _money(c.base_price),
                "maxGuests": c.max_guests,
            }
            for c in categories
        ],
        "rooms": [
            {
                "id": r.external_id,
                "hotelId": hotel_id,
                "number": r.number,
                "floor": r.floor,
                "categoryId": cat_by_uuid.get(r.category_id, {}).external_id  # type: ignore[union-attr]
                if cat_by_uuid.get(r.category_id)
                else str(r.category_id),
                "status": "available" if r.status == "reserved" else r.status,
                "facilities": r.facilities or [],
                "basePrice": _money(r.base_price),
                "assignedStaffId": r.assigned_staff_id,
                "urgentCleaning": r.urgent_cleaning,
                "notes": r.notes,
            }
            for r in rooms
        ],
        "guests": [
            {
                "id": g.external_id,
                "hotelId": hotel_id,
                "fullName": g.full_name,
                "email": g.email,
                "phone": g.phone,
                "idProofType": g.id_proof_type,
                "idProofNumber": g.id_proof_number,
                "address": g.address,
                "idProofDocumentName": g.id_proof_document_name,
                "idProofDocumentDataUrl": resolve_document_url_for_client(g.id_proof_document_data_url),
                "idProofDocumentMimeType": g.id_proof_document_mime_type,
                "createdAt": _iso_date(g.created_at),
            }
            for g in guests
        ],
        "bookings": [
            {
                "id": b.external_id,
                "hotelId": hotel_id,
                "guestId": guest_by_uuid.get(b.guest_id).external_id if guest_by_uuid.get(b.guest_id) else str(b.guest_id),  # type: ignore[union-attr]
                "roomId": room_by_uuid.get(b.room_id).external_id if room_by_uuid.get(b.room_id) else str(b.room_id),  # type: ignore[union-attr]
                "checkIn": _iso_date(b.check_in),
                "checkOut": _iso_date(b.check_out),
                "guestsCount": b.guests_count,
                "status": b.status,
                "advancePaid": _money(b.advance_paid),
                "totalAmount": _money(b.total_amount),
                "createdAt": _iso_date(b.created_at),
                "specialRequests": b.special_requests,
                "purposeOfVisit": b.purpose_of_visit,
                "reservationId": reservation_by_uuid.get(b.reservation_id).external_id
                if b.reservation_id and reservation_by_uuid.get(b.reservation_id)
                else None,
            }
            for b in bookings
        ],
        "payments": [
            {
                "id": p.external_id,
                "bookingId": booking_by_uuid.get(p.booking_id).external_id if booking_by_uuid.get(p.booking_id) else str(p.booking_id),  # type: ignore[union-attr]
                "amount": _money(p.amount),
                "method": p.method,
                "paidAt": _iso_date(p.paid_at),
                "note": p.note,
            }
            for p in payments
        ],
        "tasks": [
            {
                "id": t.external_id,
                "roomId": room_by_uuid.get(t.room_id).external_id if room_by_uuid.get(t.room_id) else str(t.room_id),  # type: ignore[union-attr]
                "status": t.status,
                "assignedTo": t.assigned_to,
                "startedAt": _iso_dt(t.started_at),
                "completedAt": _iso_dt(t.completed_at),
                "maintenanceNote": t.maintenance_note,
                "checklistSkipped": t.checklist_skipped,
                "urgent": t.urgent,
            }
            for t in tasks
        ],
        "notifications": [
            {
                "id": n.external_id,
                "hotelId": hotel_id,
                "title": n.title,
                "body": n.body,
                "createdAt": _iso_dt(n.created_at) or datetime.now(timezone.utc).isoformat(),
                "read": n.read,
            }
            for n in notifications
        ],
    }


def create_hotel_room_category(db: Session, property: HotelProperty, body: Mapping[str, Any]) -> dict:
    external_id = body.get("externalId") or new_external_id("cat")
    row = HotelRoomCategory(
        property_id=property.id,
        external_id=external_id,
        name=body["name"],
        description=body.get("description") or "",
        base_price=str(body["basePrice"]),
        max_guests=int(body.get("maxGuests", 2)),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.external_id,
        "name": row.name,
        "description": row.description,
        "basePrice": _money(row.base_price),
        "maxGuests": row.max_guests,
    }


def create_hotel_room(db: Session, property: HotelProperty, body: Mapping[str, Any]) -> dict:
    _cats, _, _, _, _, cat_by_ext, _, _, _, _, _ = _load_maps(db, property.id)
    category = cat_by_ext.get(body["categoryId"])
    if not category:
        raise HotelValidationError("Unknown room category")
    row = HotelRoom(
        property_id=property.id,
        category_id=category.id,
        external_id=body.get("externalId") or new_external_id("r"),
        number=_require_room_number(body["number"]),
        floor=int(body["floor"]),
        status=body.get("status", "available"),
        facilities=body.get("facilities") or [],
        base_price=str(body["basePrice"]),
        assigned_staff_id=body.get("assignedStaffId"),
        urgent_cleaning=bool(body.get("urgentCleaning", False)),
        notes=body.get("notes"),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _map_room(row, property.external_id, category.external_id)


def _map_room(row: HotelRoom, hotel_id: str, category_external: str) -> dict:
    return {
        "id": row.external_id,
        "hotelId": hotel_id,
        "number": row.number,
        "floor": row.floor,
        "categoryId": category_external,
        "status": row.status,
        "facilities": row.facilities or [],
        "basePrice": _money(row.base_price),
        "assignedStaffId": row.assigned_staff_id,
        "urgentCleaning": row.urgent_cleaning,
        "notes": row.notes,
    }


def update_hotel_room(
    db: Session, property: HotelProperty, room_external_id: str, body: Mapping[str, Any]
) -> Optional[dict]:
    _c, _r, _g, _b, cat_by_uuid, cat_by_ext, _, room_by_ext, *_ = _load_maps(db, property.id)
    existing = room_by_ext.get(room_external_id)
    if not existing:
        return None
    category_uuid = existing.category_id
    if body.get("categoryId"):
        cat = cat_by_ext.get(body["categoryId"])
        if not cat:
            raise HotelValidationError("Unknown room category")
        category_uuid = cat.id
    existing.category_id = category_uuid
    if "number" in body:
        existing.number = _require_room_number(body["number"])
    if "floor" in body:
        existing.floor = int(body["floor"])
    if "status" in body:
        existing.status = body["status"]
    if "facilities" in body:
        existing.facilities = body["facilities"]
    if "basePrice" in body:
        existing.base_price = str(body["basePrice"])
    if "assignedStaffId" in body:
        existing.assigned_staff_id = body.get("assignedStaffId")
    if "urgentCleaning" in body:
        existing.urgent_cleaning = bool(body["urgentCleaning"])
    if "notes" in body:
        existing.notes = body.get("notes")
    existing.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(existing)
    cat_ext = cat_by_uuid[category_uuid].external_id if category_uuid in cat_by_uuid else str(category_uuid)
    return _map_room(existing, property.external_id, cat_ext)


def delete_hotel_room(db: Session, property: HotelProperty, room_external_id: str) -> bool:
    _, _, _, _, _, _, _, room_by_ext, *_ = _load_maps(db, property.id)
    room = room_by_ext.get(room_external_id)
    if not room:
        return False
    if db.scalars(
        select(HotelBooking.id).where(
            and_(HotelBooking.property_id == property.id, HotelBooking.room_id == room.id)
        )
    ).first():
        raise HotelConflictError("Room has bookings and cannot be deleted")
    db.delete(room)
    db.commit()
    return True


def upsert_hotel_guest(db: Session, property: HotelProperty, body: Mapping[str, Any]) -> dict:
    today = date.today()
    payload = dict(body)
    validate_guest_id_proof_document(payload)
    guest_ref = str(payload.get("id") or "").strip() or None
    persist_guest_id_proof_to_s3(payload, property_external_id=property.external_id, guest_external_id=guest_ref)
    if payload.get("id"):
        _, _, _, _, _, _, _, _, guest_by_ext, guest_by_uuid, _ = _load_maps(db, property.id)
        existing = guest_by_ext.get(payload["id"])
        if not existing and _is_uuid(str(payload["id"])):
            existing = guest_by_uuid.get(uuid.UUID(str(payload["id"])))
        if existing:
            existing.full_name = payload["fullName"]
            existing.email = payload.get("email") or existing.email
            existing.phone = payload.get("phone") or existing.phone
            existing.id_proof_type = payload.get("idProofType") or existing.id_proof_type
            existing.id_proof_number = payload.get("idProofNumber") or existing.id_proof_number
            existing.address = payload.get("address") or existing.address
            if "idProofDocumentName" in payload:
                existing.id_proof_document_name = payload.get("idProofDocumentName")
            if "idProofDocumentDataUrl" in payload:
                existing.id_proof_document_data_url = payload.get("idProofDocumentDataUrl")
            if "idProofDocumentMimeType" in payload:
                existing.id_proof_document_mime_type = payload.get("idProofDocumentMimeType")
            db.commit()
            db.refresh(existing)
            return _map_guest(existing, property.external_id)
    row = HotelGuest(
        property_id=property.id,
        external_id=payload.get("id") or new_external_id("g"),
        full_name=payload["fullName"],
        email=payload.get("email") or "",
        phone=payload.get("phone") or "",
        id_proof_type=payload.get("idProofType") or "",
        id_proof_number=payload.get("idProofNumber") or "",
        address=payload.get("address") or "",
        id_proof_document_name=payload.get("idProofDocumentName"),
        id_proof_document_data_url=payload.get("idProofDocumentDataUrl"),
        id_proof_document_mime_type=payload.get("idProofDocumentMimeType"),
        created_at=today,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _map_guest(row, property.external_id)


def _map_guest(row: HotelGuest, hotel_id: str) -> dict:
    return {
        "id": row.external_id,
        "hotelId": hotel_id,
        "fullName": row.full_name,
        "email": row.email,
        "phone": row.phone,
        "idProofType": row.id_proof_type,
        "idProofNumber": row.id_proof_number,
        "address": row.address,
        "idProofDocumentName": row.id_proof_document_name,
        "idProofDocumentDataUrl": resolve_document_url_for_client(row.id_proof_document_data_url),
        "idProofDocumentMimeType": row.id_proof_document_mime_type,
        "createdAt": _iso_date(row.created_at),
    }


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def get_guest_id_proof_view(db: Session, property: HotelProperty, guest_external_id: str) -> dict:
    guest = _resolve_guest(db, property.id, guest_external_id)
    if not guest or not guest.id_proof_document_data_url:
        raise HotelNotFoundError("Guest ID document not found")
    view_url = resolve_document_url_for_client(guest.id_proof_document_data_url)
    if not view_url:
        raise HotelNotFoundError("Guest ID document not found")
    mime = (guest.id_proof_document_mime_type or "application/octet-stream").split(";")[0].strip()
    return {
        "guestId": guest.external_id,
        "fileName": guest.id_proof_document_name,
        "mimeType": mime,
        "viewUrl": view_url,
        "storage": "s3" if str(guest.id_proof_document_data_url).startswith("s3://") else "inline",
    }


def get_guest_id_proof_download(
    db: Session, property: HotelProperty, guest_external_id: str
) -> tuple[bytes, str, str]:
    guest = _resolve_guest(db, property.id, guest_external_id)
    if not guest or not guest.id_proof_document_data_url:
        raise HotelNotFoundError("Guest ID document not found")
    stored = str(guest.id_proof_document_data_url)
    file_name = (guest.id_proof_document_name or "guest-id-document").strip() or "guest-id-document"
    mime = (guest.id_proof_document_mime_type or "application/octet-stream").split(";")[0].strip()
    if is_s3_document_ref(stored):
        payload = get_s3_object_bytes(stored)
        return payload, mime, file_name
    if stored.startswith("data:"):
        payload, mime_from_data = decode_data_url(stored)
        return payload, mime_from_data or mime, file_name
    raise HotelNotFoundError("Guest ID document not found")


def _resolve_guest(db: Session, property_id: uuid.UUID, guest_ref: str) -> Optional[HotelGuest]:
    row = db.scalars(
        select(HotelGuest).where(
            and_(HotelGuest.property_id == property_id, HotelGuest.external_id == str(guest_ref))
        )
    ).first()
    if row:
        return row
    if _is_uuid(guest_ref):
        return db.get(HotelGuest, uuid.UUID(guest_ref))
    return None


def _resolve_room(db: Session, property_id: uuid.UUID, room_ref: str) -> Optional[HotelRoom]:
    row = db.scalars(
        select(HotelRoom).where(
            and_(HotelRoom.property_id == property_id, HotelRoom.external_id == str(room_ref))
        )
    ).first()
    if row:
        return row
    if _is_uuid(room_ref):
        return db.get(HotelRoom, uuid.UUID(room_ref))
    return None


def _resolve_booking(
    db: Session, property_id: uuid.UUID, booking_external: str, *, for_update: bool = False
) -> Optional[HotelBooking]:
    query = select(HotelBooking).where(HotelBooking.property_id == property_id)
    if for_update:
        query = query.with_for_update()
    row = db.scalars(
        query.where(HotelBooking.external_id == booking_external)
    ).first()
    if row:
        return row
    if _is_uuid(booking_external):
        return db.scalars(query.where(HotelBooking.id == uuid.UUID(booking_external))).first()
    return None


def create_hotel_booking(db: Session, property: HotelProperty, body: Mapping[str, Any]) -> dict:
    guest = _resolve_guest(db, property.id, str(body["guestId"]))
    room = _resolve_room(db, property.id, str(body["roomId"]))
    if not guest:
        raise HotelNotFoundError("Guest not found")
    if not room:
        raise HotelNotFoundError("Room not found")
    if str(body["checkOut"]) <= str(body["checkIn"]):
        raise HotelValidationError("checkOut must be after checkIn")

    category = db.get(HotelRoomCategory, room.category_id)
    if category and int(body.get("guestsCount", 1)) > category.max_guests:
        raise HotelValidationError(f"guestsCount exceeds category limit ({category.max_guests})")

    check_in_date = date.fromisoformat(str(body["checkIn"])[:10])
    check_out_date = date.fromisoformat(str(body["checkOut"])[:10])

    nights = _nights(str(body["checkIn"]), str(body["checkOut"]))
    total = body.get("totalAmount")
    if total is None:
        total = round(_money(room.base_price) * nights * (1.05 if int(body.get("guestsCount", 1)) > 1 else 1))
    today = date.today()

    overlap = db.scalars(
        select(HotelBooking.id).where(
            and_(
                HotelBooking.property_id == property.id,
                HotelBooking.room_id == room.id,
                HotelBooking.status.in_(ACTIVE_BOOKING),
                HotelBooking.check_in < check_out_date,
                HotelBooking.check_out > check_in_date,
            )
        )
    ).first()
    if overlap:
        raise HotelConflictError("Room already has a booking for these dates")

    if room.status not in BOOKABLE_ROOM and room.status != "reserved":
        raise HotelConflictError(f"Room is not available (status: {room.status})")

    booking = HotelBooking(
        property_id=property.id,
        external_id=new_external_id("b"),
        guest_id=guest.id,
        room_id=room.id,
        check_in=check_in_date,
        check_out=check_out_date,
        guests_count=int(body["guestsCount"]),
        status="confirmed",
        advance_paid=str(body.get("advancePaid", 0)),
        total_amount=str(total),
        special_requests=body.get("specialRequests"),
        purpose_of_visit=body.get("purposeOfVisit"),
        created_at=today,
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return {
        "id": booking.external_id,
        "hotelId": property.external_id,
        "guestId": guest.external_id,
        "roomId": room.external_id,
        "checkIn": _iso_date(booking.check_in),
        "checkOut": _iso_date(booking.check_out),
        "guestsCount": booking.guests_count,
        "status": booking.status,
        "advancePaid": _money(booking.advance_paid),
        "totalAmount": _money(booking.total_amount),
        "createdAt": _iso_date(booking.created_at),
        "specialRequests": booking.special_requests,
        "purposeOfVisit": booking.purpose_of_visit,
    }


def _booking_dto(
    booking: HotelBooking,
    property: HotelProperty,
    guest: HotelGuest,
    room: HotelRoom,
) -> dict:
    return {
        "id": booking.external_id,
        "hotelId": property.external_id,
        "guestId": guest.external_id,
        "roomId": room.external_id,
        "checkIn": _iso_date(booking.check_in),
        "checkOut": _iso_date(booking.check_out),
        "guestsCount": booking.guests_count,
        "status": booking.status,
        "advancePaid": _money(booking.advance_paid),
        "totalAmount": _money(booking.total_amount),
        "createdAt": _iso_date(booking.created_at),
        "specialRequests": booking.special_requests,
        "purposeOfVisit": booking.purpose_of_visit,
    }


def extend_hotel_booking(
    db: Session,
    property: HotelProperty,
    booking_external_id: str,
    *,
    extra_nights: int = 1,
) -> dict:
    booking = _resolve_booking(db, property.id, booking_external_id)
    if not booking:
        raise HotelNotFoundError("Booking not found")
    if booking.status not in ACTIVE_BOOKING:
        raise HotelConflictError(f"Cannot extend booking with status {booking.status}")

    nights_to_add = max(1, min(int(extra_nights), 30))
    current_out = booking.check_out
    new_out_date = current_out + timedelta(days=nights_to_add)
    guest = db.get(HotelGuest, booking.guest_id)
    room = db.get(HotelRoom, booking.room_id)
    if not guest or not room:
        raise HotelNotFoundError("Booking guest or room not found")

    overlap = db.scalars(
        select(HotelBooking.id).where(
            and_(
                HotelBooking.property_id == property.id,
                HotelBooking.room_id == booking.room_id,
                HotelBooking.id != booking.id,
                HotelBooking.status.in_(ACTIVE_BOOKING),
                HotelBooking.check_in < new_out_date,
                HotelBooking.check_out > booking.check_in,
            )
        )
    ).first()
    if overlap:
        raise HotelConflictError("Room is already booked for the extended dates")

    extra_nights_count = (new_out_date - current_out).days
    if extra_nights_count > 0:
        multiplier = 1.05 if booking.guests_count > 1 else 1
        add_amount = round(_money(room.base_price) * extra_nights_count * multiplier)
        booking.total_amount = str(_money(booking.total_amount) + add_amount)

    booking.check_out = new_out_date
    db.commit()
    db.refresh(booking)
    return _booking_dto(booking, property, guest, room)


def check_in_hotel_booking(db: Session, property: HotelProperty, booking_external_id: str) -> bool:
    booking = _resolve_booking(db, property.id, booking_external_id)
    if not booking:
        return False
    if booking.status not in ("confirmed", "pending"):
        raise HotelConflictError(f"Cannot check in booking with status {booking.status}")
    booking.status = "checked_in"
    room = db.get(HotelRoom, booking.room_id)
    if room:
        room.status = "occupied"
        room.updated_at = datetime.now(timezone.utc)
    db.commit()
    return True


def check_out_hotel_booking(
    db: Session, property: HotelProperty, booking_external_id: str, *, photos: list[tuple[str, bytes]] | None = None
) -> bool:
    booking = _resolve_booking(db, property.id, booking_external_id, for_update=True)
    if not booking:
        return False
    if booking.status != "checked_in":
        raise HotelConflictError(f"Cannot check out booking with status {booking.status}")
    booking.status = "checked_out"
    for position, (content_type, content) in enumerate(photos or [], start=1):
        db.add(HotelCheckoutPhoto(
            booking_id=booking.id, position=position, content_type=content_type, content=content
        ))
    room = db.get(HotelRoom, booking.room_id)
    if room:
        room.status = "dirty"
        room.updated_at = datetime.now(timezone.utc)
        db.add(
            HotelHousekeepingTask(
                property_id=property.id,
                external_id=new_external_id("hk"),
                room_id=room.id,
                status="pending",
                assigned_to=UNASSIGNED_HK,
                urgent=False,
            )
        )
    db.commit()
    return True


def list_checkout_photo_positions(db: Session, booking_id: uuid.UUID) -> list[int]:
    return list(db.scalars(
        select(HotelCheckoutPhoto.position)
        .where(HotelCheckoutPhoto.booking_id == booking_id)
        .order_by(HotelCheckoutPhoto.position)
    ))


def get_checkout_photo(db: Session, booking_id: uuid.UUID, position: int) -> HotelCheckoutPhoto | None:
    return db.get(HotelCheckoutPhoto, (booking_id, position))


def cancel_hotel_booking(db: Session, property: HotelProperty, booking_external_id: str) -> bool:
    booking = _resolve_booking(db, property.id, booking_external_id)
    if not booking:
        return False
    if booking.status in ("cancelled", "checked_out"):
        raise HotelConflictError(f"Cannot cancel booking with status {booking.status}")
    booking.status = "cancelled"
    room = db.get(HotelRoom, booking.room_id)
    if room and room.status in ("occupied", "reserved"):
        room.status = "available"
        room.updated_at = datetime.now(timezone.utc)
    db.commit()
    return True


def create_hotel_payment(db: Session, property: HotelProperty, body: Mapping[str, Any]) -> dict:
    booking = _resolve_booking(db, property.id, body["bookingId"])
    if not booking:
        raise HotelNotFoundError("Booking not found")
    paid_at = body.get("paidAt") or date.today().isoformat()
    amount = float(body["amount"])
    total = _money(booking.total_amount)
    paid = _money(booking.advance_paid)
    if total > 0 and paid + amount > total + 0.009:
        raise HotelValidationError(
            f"Payment of {amount} exceeds remaining balance ({max(0, total - paid)})"
        )
    payment = HotelPayment(
        property_id=property.id,
        external_id=new_external_id("p"),
        booking_id=booking.id,
        amount=str(amount),
        method=body["method"],
        paid_at=date.fromisoformat(str(paid_at)[:10]),
        note=body.get("note"),
    )
    booking.advance_paid = str(paid + amount)
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return {
        "id": payment.external_id,
        "bookingId": booking.external_id,
        "amount": amount,
        "method": payment.method,
        "paidAt": _iso_date(payment.paid_at),
        "note": payment.note,
    }


def _demo_property_slug(property: HotelProperty) -> str:
    known = {
        "hotel-bengaluru": "blr",
        "hotel-goa": "goa",
        "hotel-mumbai": "mum",
    }
    if property.external_id in known:
        return known[property.external_id]
    tail = property.external_id.removeprefix("hotel-")
    return tail.split("-")[0][:8] or "prop"


def _clear_property_inventory(db: Session, property_id: uuid.UUID) -> None:
    booking_ids = select(HotelBooking.id).where(HotelBooking.property_id == property_id)
    db.execute(delete(HotelPayment).where(HotelPayment.booking_id.in_(booking_ids)))
    db.execute(delete(HotelBooking).where(HotelBooking.property_id == property_id))
    db.execute(delete(HotelGuest).where(HotelGuest.property_id == property_id))
    db.execute(delete(HotelNotification).where(HotelNotification.property_id == property_id))
    db.execute(delete(HotelHousekeepingTask).where(HotelHousekeepingTask.property_id == property_id))
    db.execute(delete(HotelRoom).where(HotelRoom.property_id == property_id))
    db.execute(delete(HotelRoomCategory).where(HotelRoomCategory.property_id == property_id))
    db.flush()


def bootstrap_hotel_property_demo(db: Session, property: HotelProperty, *, force: bool = False) -> dict:
    has_rooms = db.scalars(select(HotelRoom.id).where(HotelRoom.property_id == property.id).limit(1)).first()
    if has_rooms and not force:
        return get_hotel_operations_snapshot(db, property)
    today = date.today()
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:pid))"), {"pid": str(property.id)})
    if has_rooms and force:
        _clear_property_inventory(db, property.id)
    slug = _demo_property_slug(property)
    branch_number, branch_code = _branch_meta(property.external_id)
    room_no_base = branch_number * 100 if branch_number > 0 else {"blr": 100, "goa": 200, "mum": 300}.get(slug, 100)
    stay_offset = max(0, branch_number - 1)
    categories = [
        HotelRoomCategory(
            property_id=property.id,
            external_id=f"cat-{slug}-standard",
            name="Standard",
            description="Queen bed",
            base_price="3200",
            max_guests=2,
        ),
        HotelRoomCategory(
            property_id=property.id,
            external_id=f"cat-{slug}-deluxe",
            name="Deluxe",
            description="King bed, city view",
            base_price="4500",
            max_guests=2,
        ),
        HotelRoomCategory(
            property_id=property.id,
            external_id=f"cat-{slug}-suite",
            name="Suite",
            description="Living area + balcony",
            base_price="7800",
            max_guests=4,
        ),
    ]
    db.add_all(categories)
    db.flush()
    cat = {c.external_id: c for c in categories}
    room_ids = (f"{slug}-r-1", f"{slug}-r-2", f"{slug}-r-3")
    room_numbers = (str(room_no_base + 1), str(room_no_base + 2), str(room_no_base + 3))
    branch_note = f"Branch {branch_number} ({branch_code})" if branch_number > 0 else branch_code
    rooms = [
        HotelRoom(
            property_id=property.id,
            category_id=cat[f"cat-{slug}-standard"].id,
            external_id=room_ids[0],
            number=room_numbers[0],
            floor=room_no_base // 100,
            status="available",
            facilities=["Wi-Fi", "AC"],
            base_price="3200",
            notes=branch_note,
        ),
        HotelRoom(
            property_id=property.id,
            category_id=cat[f"cat-{slug}-deluxe"].id,
            external_id=room_ids[1],
            number=room_numbers[1],
            floor=room_no_base // 100,
            status="occupied",
            facilities=["Wi-Fi", "AC", "Minibar"],
            base_price="4500",
            notes=branch_note,
        ),
        HotelRoom(
            property_id=property.id,
            category_id=cat[f"cat-{slug}-deluxe"].id,
            external_id=room_ids[2],
            number=room_numbers[2],
            floor=room_no_base // 100,
            status="available",
            facilities=["Wi-Fi", "AC"],
            base_price="4500",
            notes=branch_note,
        ),
    ]
    db.add_all(rooms)
    db.flush()
    guest_profiles = {
        "blr": ("g-blr-1", "Ananya Rao", "ananya.rao@example.com", "Bengaluru, KA"),
        "goa": ("g-goa-1", "Ravi Menon", "ravi.menon@example.com", "Panaji, GA"),
        "mum": ("g-mum-1", "Priya Shah", "priya.shah@example.com", "Mumbai, MH"),
    }
    g_ext, g_name, g_email, g_address = guest_profiles.get(
        slug, (f"g-{slug}-1", "Demo Guest", "guest@example.com", property.city or "")
    )
    guest = HotelGuest(
        property_id=property.id,
        external_id=g_ext,
        full_name=g_name,
        email=g_email,
        phone="+91 98765 43210",
        id_proof_type="Aadhaar",
        id_proof_number="XXXX-1234",
        address=g_address,
        created_at=today,
    )
    db.add(guest)
    db.flush()
    r2 = next(r for r in rooms if r.external_id == room_ids[1])
    r3 = next(r for r in rooms if r.external_id == room_ids[2])
    db.add_all(
        [
            HotelBooking(
                property_id=property.id,
                external_id=f"b-{slug}-1",
                guest_id=guest.id,
                room_id=r3.id,
                check_in=today + timedelta(days=stay_offset),
                check_out=today + timedelta(days=2 + stay_offset),
                guests_count=2,
                status="confirmed",
                advance_paid="2000",
                total_amount="9000",
                created_at=today,
            ),
            HotelBooking(
                property_id=property.id,
                external_id=f"b-{slug}-2",
                guest_id=guest.id,
                room_id=r2.id,
                check_in=today + timedelta(days=stay_offset),
                check_out=today + timedelta(days=1 + stay_offset),
                guests_count=1,
                status="checked_in",
                advance_paid="4500",
                total_amount="4500",
                created_at=today,
            ),
        ]
    )
    db.add(
        HotelNotification(
            property_id=property.id,
            external_id="n-1",
            title="Welcome",
            body="Demo property seeded from platform-api.",
            read=False,
        )
    )
    db.commit()
    return get_hotel_operations_snapshot(db, property)


def start_hotel_room_cleaning(db: Session, property: HotelProperty, room_external_id: str) -> bool:
    _, _, _, _, _, _, _, room_by_ext, *_ = _load_maps(db, property.id)
    room = room_by_ext.get(room_external_id)
    if not room:
        return False
    room.status = "cleaning"
    room.assigned_staff_id = None
    room.updated_at = datetime.now(timezone.utc)
    tasks = db.scalars(
        select(HotelHousekeepingTask).where(
            and_(HotelHousekeepingTask.property_id == property.id, HotelHousekeepingTask.room_id == room.id)
        )
    ).all()
    pending = next((t for t in tasks if t.status in ("pending", "in_progress")), None)
    if pending:
        pending.status = "in_progress"
        pending.started_at = datetime.now(timezone.utc)
        pending.updated_at = datetime.now(timezone.utc)
    else:
        db.add(
            HotelHousekeepingTask(
                property_id=property.id,
                external_id=new_external_id("hk"),
                room_id=room.id,
                status="in_progress",
                assigned_to=UNASSIGNED_HK,
                started_at=datetime.now(timezone.utc),
                urgent=room.urgent_cleaning,
            )
        )
    db.commit()
    return True


def complete_hotel_room_cleaning(
    db: Session, property: HotelProperty, room_external_id: str, checklist_skipped: Optional[list] = None
) -> bool:
    _, _, _, _, _, _, _, room_by_ext, *_ = _load_maps(db, property.id)
    room = room_by_ext.get(room_external_id)
    if not room:
        return False
    room.status = "available"
    room.urgent_cleaning = False
    room.assigned_staff_id = None
    room.updated_at = datetime.now(timezone.utc)
    tasks = db.scalars(
        select(HotelHousekeepingTask).where(
            and_(HotelHousekeepingTask.property_id == property.id, HotelHousekeepingTask.room_id == room.id)
        )
    ).all()
    active = next((t for t in tasks if t.status != "completed"), None)
    skipped = checklist_skipped or []
    if active:
        active.status = "completed"
        active.completed_at = datetime.now(timezone.utc)
        active.checklist_skipped = skipped or None
        active.updated_at = datetime.now(timezone.utc)
    if skipped:
        db.add(
            HotelNotification(
                property_id=property.id,
                external_id=new_external_id("n"),
                title=f"Cleaning checklist — Room {room.number}",
                body=f"Not done: {', '.join(skipped)}",
                read=False,
            )
        )
    db.commit()
    return True


def report_hotel_room_maintenance(
    db: Session, property: HotelProperty, room_external_id: str, note: str
) -> bool:
    _, _, _, _, _, _, _, room_by_ext, *_ = _load_maps(db, property.id)
    room = room_by_ext.get(room_external_id)
    if not room:
        return False
    room.status = "maintenance"
    room.notes = note
    room.updated_at = datetime.now(timezone.utc)
    db.add(
        HotelNotification(
            property_id=property.id,
            external_id=new_external_id("n"),
            title=f"Maintenance — Room {room.number}",
            body=note,
            read=False,
        )
    )
    db.commit()
    return True


def mark_hotel_notification_read(
    db: Session, property: HotelProperty, notification_external_id: str
) -> bool:
    row = db.scalars(
        select(HotelNotification).where(
            and_(
                HotelNotification.property_id == property.id,
                HotelNotification.external_id == notification_external_id,
            )
        )
    ).first()
    if not row:
        return False
    row.read = True
    db.commit()
    return True

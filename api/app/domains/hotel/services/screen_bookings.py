from __future__ import annotations

from typing import Any

from app.infrastructure.storage.s3 import resolve_document_url_for_client


def _guest_id_proof_view_url(guest: dict, key: str = "idProofDocumentDataUrl") -> str | None:
    """HTTPS presign for the screen payload; omit huge data: URLs."""
    raw = guest.get(key)
    if not raw or not isinstance(raw, str):
        return None
    if raw.startswith("data:"):
        return None
    if raw.startswith("s3://"):
        try:
            resolved = resolve_document_url_for_client(raw)
            if resolved and not resolved.startswith("s3://") and not resolved.startswith("data:"):
                return resolved
        except Exception:
            return None
        return None
    return raw


def _back_id_proof_fields(row: dict) -> dict:
    fields = {}
    for key in ("idProofDocumentBackName", "idProofDocumentBackMimeType"):
        if row.get(key):
            fields[key] = row[key]
    view_url = _guest_id_proof_view_url(row, "idProofDocumentBackDataUrl")
    if view_url:
        fields["idProofDocumentBackDataUrl"] = view_url
    return fields


def _map_bookings_screen_guest(guest: dict) -> dict:
    view_url = _guest_id_proof_view_url(guest)
    name = guest.get("idProofDocumentName")
    mime = guest.get("idProofDocumentMimeType")
    has_doc = bool(name or view_url or guest.get("idProofDocumentDataUrl"))

    row: dict[str, Any] = {
        "id": guest["id"],
        "hotelId": guest["hotelId"],
        "fullName": guest["fullName"],
        "phone": guest.get("phone") or "",
        "email": guest.get("email") or "",
        "idProofType": guest.get("idProofType") or "",
        "idProofNumber": guest.get("idProofNumber") or "",
        **_back_id_proof_fields(guest),
    }
    if has_doc:
        row["hasIdProofDocument"] = True
        if name:
            row["idProofDocumentName"] = name
        if mime:
            row["idProofDocumentMimeType"] = mime
        if view_url:
            row["idProofDocumentViewUrl"] = view_url
    return row


def _map_bookings_screen_room(room: dict) -> dict:
    return {
        "id": room["id"],
        "hotelId": room["hotelId"],
        "number": room["number"],
        "floor": room["floor"],
    }


def _map_companion_id_proof(row: dict) -> dict:
    view_url = _guest_id_proof_view_url(row)
    out: dict[str, Any] = {
        "fullName": row.get("fullName") or "",
        "idProofType": row.get("idProofType") or "",
        "relation": row.get("relation") or "",
        **_back_id_proof_fields(row),
    }
    name = row.get("idProofDocumentName")
    mime = row.get("idProofDocumentMimeType")
    if name:
        out["idProofDocumentName"] = name
    if mime:
        out["idProofDocumentMimeType"] = mime
    if view_url:
        out["idProofDocumentViewUrl"] = view_url
    return out


def _map_bookings_screen_booking(booking: dict) -> dict:
    raw = booking.get("companionIdProofs") or []
    companions = [_map_companion_id_proof(c) for c in raw if isinstance(c, dict)]
    mapped = dict(booking)
    if companions:
        mapped["companionIdProofs"] = companions
    else:
        mapped.pop("companionIdProofs", None)
    return mapped


def build_reception_bookings_screen_body(meta: dict, snapshot: dict) -> dict:
    bookings = snapshot["bookings"]
    guest_ids = {b["guestId"] for b in bookings}
    room_ids = {b["roomId"] for b in bookings}
    booking_ids = {b["id"] for b in bookings}

    guests_by_id = {g["id"]: g for g in snapshot["guests"]}
    rooms_by_id = {r["id"]: r for r in snapshot["rooms"]}

    hotel_id = snapshot["property"]["id"]
    guests: list[dict] = []
    for gid in sorted(guest_ids):
        if gid in guests_by_id:
            guests.append(_map_bookings_screen_guest(guests_by_id[gid]))
            continue
        name = ""
        for b in bookings:
            if b.get("guestId") == gid:
                name = str(b.get("guestName") or "").strip()
                break
        if name:
            guests.append(
                {
                    "id": gid,
                    "hotelId": hotel_id,
                    "fullName": name,
                    "phone": "",
                    "email": "",
                    "idProofType": "",
                    "idProofNumber": "",
                }
            )
    rooms = [_map_bookings_screen_room(rooms_by_id[rid]) for rid in sorted(room_ids) if rid in rooms_by_id]
    payments = [p for p in snapshot.get("payments", []) if p.get("bookingId") in booking_ids]

    return {
        "meta": meta,
        "property": snapshot["property"],
        "rooms": rooms,
        "guests": guests,
        "bookings": [_map_bookings_screen_booking(b) for b in bookings],
        "payments": payments,
    }
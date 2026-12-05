"""Guest invite flow — Postgres-backed."""
from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domains.hotel.services import operations as ops
from app.domains.hotel.services.guest_invite_db import (
    complete_invite,
    create_invite,
    find_property_and_room,
    get_invite,
    invite_to_api,
    public_invite_payload,
)
from app.domains.hotel.services.id_proof import validate_guest_id_proof_document
from app.db.models.hotel import HotelProperty


def refresh_invites_from_disk() -> None:
    """Legacy no-op."""


def create_hotel_guest_invite(db: Session, organization_id: uuid.UUID, input: dict[str, Any]) -> dict:
    property_row: Optional[HotelProperty] = None
    if input.get("propertyId"):
        property_row = ops.resolve_property_for_org(db, organization_id, str(input["propertyId"]))
    if not property_row:
        property_row = db.scalars(
            select(HotelProperty).where(HotelProperty.organization_id == organization_id).limit(1)
        ).first()
    if not property_row:
        raise ValueError("No hotel property found for this organization")

    located = find_property_and_room(db, organization_id, str(input["roomId"]))
    if not located:
        raise ValueError("Room not found")
    prop, _room = located

    return create_invite(
        db,
        organization_id,
        property_row=prop,
        room_external_id=str(input["roomId"]),
        phone=str(input["phone"]),
        check_in=str(input["checkIn"]),
        check_out=str(input["checkOut"]),
        invite_kind=input.get("inviteKind") or "room_book",
        token=(input.get("token") or "").strip() or None,
    )


def get_public_guest_invite(db: Session, token: str) -> Optional[dict]:
    invite = get_invite(db, token)
    if not invite:
        return None
    return public_invite_payload(db, invite)


def complete_guest_book_via_invite(db: Session, token: str, body: dict[str, Any]) -> dict:
    invite = get_invite(db, token)
    if not invite or invite.invite_kind != "room_book":
        raise ValueError("Invite not found")
    if invite.status == "completed":
        return {"bookingId": invite.booking_external_id or "", "alreadyCompleted": True}

    prop = ops.resolve_property_for_org(db, invite.organization_id, invite.property_external_id)
    if not prop:
        raise ValueError("Property not found")

    phone = str(body["phone"])
    email = (body.get("email") or "").strip() or f"{''.join(c for c in phone if c.isdigit())}@guest.local"
    guest_payload = {
        "fullName": body["fullName"],
        "email": email,
        "phone": phone,
        "idProofType": body.get("idProofType") or "",
        "idProofNumber": body.get("idProofNumber") or "",
        "address": body.get("address") or "",
        "idProofDocumentName": body.get("idProofDocumentName"),
        "idProofDocumentDataUrl": body.get("idProofDocumentDataUrl"),
        "idProofDocumentBase64": body.get("idProofDocumentBase64"),
        "idProofDocumentMimeType": body.get("idProofDocumentMimeType"),
    }
    validate_guest_id_proof_document(guest_payload, required=True)
    guest = ops.upsert_hotel_guest(db, prop, guest_payload)
    booking = ops.create_hotel_booking(
        db,
        prop,
        {
            "guestId": guest["id"],
            "roomId": invite.room_external_id,
            "checkIn": invite.check_in.isoformat(),
            "checkOut": invite.check_out.isoformat(),
            "guestsCount": body.get("guestsCount", 1),
            "advancePaid": body.get("advancePaid", 0),
            "purposeOfVisit": body.get("purposeOfVisit"),
            "specialRequests": body.get("specialRequests"),
        },
    )
    complete_invite(db, invite, booking["id"])
    return {"bookingId": booking["id"], "alreadyCompleted": False}
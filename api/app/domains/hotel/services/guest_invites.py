"""Guest invite flow — Postgres-backed."""
from __future__ import annotations

import json
import uuid
from typing import Any, Mapping, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.hotel import HotelProperty
from app.db.models.payments import PaymentTransaction
from app.domains.hotel.services import operations as ops
from app.domains.hotel.services.guest_invite_db import (
    complete_invite,
    create_invite,
    find_property_and_room,
    get_invite,
    invite_to_api,
    public_invite_payload,
)
from app.domains.hotel.services.check_in_intake import (
    build_intake_snapshot,
    companion_rows_from_body,
    intake_from_json,
    persist_companion_member_documents,
)
from app.domains.hotel.services.errors import HotelValidationError
from app.domains.hotel.services.id_proof import (
    store_id_proof_binary_upload,
    validate_guest_identity_documents,
)
from app.domains.payments.services.guest_invite_payments import find_verified_invite_payment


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

    from app.domains.hotel.services.guest_invite_offer import offer_to_json

    offer = offer_to_json(
        {
            "allotFromTime": input.get("allotFromTime"),
            "allotToTime": input.get("allotToTime"),
            "lockedTotalInr": input.get("lockedTotalInr"),
            "guestsCount": input.get("guestsCount"),
        }
    )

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
        offer_json=offer,
    )


def get_public_guest_invite(db: Session, token: str) -> Optional[dict]:
    invite = get_invite(db, token)
    if not invite:
        return None
    return public_invite_payload(db, invite)


def upload_guest_invite_id_proof(
    db: Session,
    token: str,
    *,
    file_name: str,
    content_type: str,
    payload: bytes,
) -> dict[str, str]:
    invite = get_invite(db, token)
    if not invite or invite.invite_kind not in ("room_book", "check_in"):
        raise ValueError("Invite not found")
    if invite.status == "cancelled":
        raise ValueError("Invite cancelled")
    prop = ops.resolve_property_for_org(db, invite.organization_id, invite.property_external_id)
    if not prop:
        raise ValueError("Property not found")
    guest_ref = (invite.guest_external_id or "").strip() or None
    return store_id_proof_binary_upload(
        property_external_id=prop.external_id,
        guest_external_id=guest_ref,
        file_name=file_name,
        content_type=content_type,
        payload=payload,
    )


def _validate_invite_guest_documents(
    guest: dict[str, Any], body: dict[str, Any], guests_count: int
) -> list[Mapping[str, Any]]:
    companions = companion_rows_from_body(body)
    if len(companions) != guests_count - 1 or any(
        not str(member.get("fullName") or "").strip() for member in companions
    ):
        raise HotelValidationError("Enter details for every guest in the party")
    for index, member in enumerate([guest, *companions], start=1):
        validate_guest_identity_documents(member, f"guest {index}")
    return companions


def submit_guest_check_in(db: Session, token: str, body: dict[str, Any]) -> dict[str, Any]:
    from app.domains.hotel.services.guest_invite_offer import locked_guests_count

    invite = get_invite(db, token)
    if not invite or invite.invite_kind != "check_in":
        raise ValueError("Check-in invite not found")
    if invite.status in ("guest_submitted", "completed"):
        return {"status": invite.status, "guestId": invite.guest_external_id, "alreadySubmitted": True}

    guests_count = int(body.get("guestsCount") or body.get("memberCount") or 1)
    locked_guests_count(invite, guests_count)

    prop = ops.resolve_property_for_org(db, invite.organization_id, invite.property_external_id)
    if not prop:
        raise ValueError("Property not found")

    guest_payload = {
        "fullName": str(body["fullName"]).strip(),
        "email": (body.get("email") or "").strip(),
        "phone": str(body.get("phone") or invite.phone).strip(),
        "idProofType": str(body.get("idProofType") or "").strip(),
        "idProofNumber": str(body.get("idProofNumber") or "").strip(),
        "address": str(body.get("address") or "").strip(),
        **{key: value for key, value in body.items() if key.startswith("idProofDocument")},
    }
    members = _validate_invite_guest_documents(guest_payload, body, guests_count)
    guest = ops.upsert_hotel_guest(db, prop, guest_payload, resolve_document_urls=False)
    companions = persist_companion_member_documents(
        members,
        property_external_id=prop.external_id,
        guest_external_id=str(guest["id"]),
    )
    intake_snapshot = build_intake_snapshot({**body, **guest}, companions=companions)
    invite.guest_external_id = guest["id"]
    invite.intake_json = json.dumps(intake_snapshot, ensure_ascii=False)
    invite.status = "guest_submitted"
    db.commit()
    return {
        "status": invite.status,
        "guestId": guest["id"],
        "alreadySubmitted": False,
        "intake": intake_from_json(invite.intake_json),
    }


def guest_invite_razorpay_create_order(
    db: Session, token: str, body: dict[str, Any], settings: Settings
) -> dict[str, Any]:
    from app.domains.payments.services import guest_invite_payments as gip

    guests_count = int(body.get("guestsCount") or 1)
    return gip.initiate_invite_checkout(
        db,
        settings,
        token,
        guests_count=guests_count,
        gateway_name="razorpay",
        idempotency_key=body.get("idempotency_key"),
    )


def guest_invite_razorpay_verify_payment(
    db: Session, token: str, body: dict[str, Any], settings: Settings
) -> dict[str, Any]:
    from app.domains.payments.services import guest_invite_payments as gip

    txn_id = body.get("transaction_id")
    if txn_id:
        result = gip.verify_invite_checkout(
            db,
            settings,
            token,
            transaction_id=uuid.UUID(str(txn_id)),
            gateway_order_id=str(body.get("razorpay_order_id") or ""),
            gateway_payment_id=str(body.get("razorpay_payment_id") or ""),
            gateway_signature=str(body.get("razorpay_signature") or ""),
        )
        return {"verified": result.get("verified", False)}
    txn = db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.gateway_order_id == str(body.get("razorpay_order_id") or "").strip(),
            PaymentTransaction.order_id == token.strip(),
            PaymentTransaction.order_type == "guest_invite_booking",
        )
    )
    if txn:
        result = gip.verify_invite_checkout(
            db,
            settings,
            token,
            transaction_id=txn.id,
            gateway_order_id=str(body.get("razorpay_order_id") or ""),
            gateway_payment_id=str(body.get("razorpay_payment_id") or ""),
            gateway_signature=str(body.get("razorpay_signature") or ""),
        )
        return {"verified": result.get("verified", False)}
    return {"verified": False}


def _advance_from_verified_payment(db: Session, token: str, body: dict[str, Any]) -> float:
    method = (body.get("paymentMethod") or "").strip().lower()
    if method in ("cash",):
        return float(body.get("advancePaid") or 0)
    txn = find_verified_invite_payment(db, token)
    if not txn:
        raise ValueError("Online payment has not been verified yet")
    return txn.amount / 100.0


def complete_guest_book_via_invite(db: Session, token: str, body: dict[str, Any]) -> dict:
    invite = get_invite(db, token)
    if not invite or invite.invite_kind != "room_book":
        raise ValueError("Invite not found")
    if invite.status == "completed":
        return {"bookingId": invite.booking_external_id or "", "alreadyCompleted": True}

    prop = ops.resolve_property_for_org(db, invite.organization_id, invite.property_external_id)
    if not prop:
        raise ValueError("Property not found")

    method = (body.get("paymentMethod") or "").strip().lower()
    if method == "razorpay":
        method = "online"
    if method in ("online", "upi", "card"):
        advance = _advance_from_verified_payment(db, token, body)
    else:
        advance = float(body.get("advancePaid") or 0)

    phone = str(body["phone"])
    email = (body.get("email") or "").strip() or f"{''.join(c for c in phone if c.isdigit())}@guest.local"
    id_proof_type = str(body.get("idProofType") or "Aadhaar").strip()
    id_proof_number = str(body.get("idProofNumber") or "").strip()
    if not id_proof_number:
        raise HotelValidationError("Aadhaar or ID number is required.")
    if id_proof_type.lower() == "aadhaar":
        digits = "".join(c for c in id_proof_number if c.isdigit())
        if len(digits) != 12:
            raise HotelValidationError("Enter a valid 12-digit Aadhaar number.")

    guest_payload = {
        "fullName": body["fullName"],
        "email": email,
        "phone": phone,
        "idProofType": id_proof_type,
        "idProofNumber": id_proof_number,
        "address": body.get("address") or "",
        **{key: value for key, value in body.items() if key.startswith("idProofDocument")},
    }
    from app.domains.hotel.services.guest_invite_offer import enforce_invite_stay_dates, locked_guests_count
    from app.domains.hotel.services.guest_invite_pricing import quote_invite_stay_total_inr

    check_in, check_out = enforce_invite_stay_dates(
        invite,
        check_in=str(body.get("checkIn") or ""),
        check_out=str(body.get("checkOut") or ""),
    )
    guests_count = locked_guests_count(invite, int(body.get("guestsCount") or 1))
    companions = _validate_invite_guest_documents(guest_payload, body, guests_count)
    total_amount, _room, _nights = quote_invite_stay_total_inr(
        db, invite, guests_count=guests_count, check_in=check_in, check_out=check_out
    )
    guest = ops.upsert_hotel_guest(db, prop, guest_payload)
    booking = ops.create_hotel_booking(
        db,
        prop,
        {
            "guestId": guest["id"],
            "roomId": invite.room_external_id,
            "checkIn": check_in,
            "checkOut": check_out,
            "guestsCount": guests_count,
            "advancePaid": advance,
            "purposeOfVisit": body.get("purposeOfVisit"),
            "specialRequests": body.get("specialRequests"),
            "companionIdProofs": companions,
            **({"totalAmount": total_amount} if total_amount is not None else {}),
        },
    )
    complete_invite(db, invite, booking["id"])
    return {"bookingId": booking["id"], "alreadyCompleted": False}
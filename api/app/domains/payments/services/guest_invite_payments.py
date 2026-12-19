"""Public guest-invite / QR booking payments (tenant gateways)."""
from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.payments import PaymentTransaction
from app.domains.hotel.services.guest_invite_db import get_invite
from app.domains.hotel.services.guest_invite_pricing import quote_invite_stay_paise, quote_invite_stay_total_inr
from app.domains.payments.schemas.gateway_schemas import PaymentInitiateIn, PaymentInitiateOut, PaymentVerifyIn
from app.domains.payments.services import gateway_config_service as gw_svc
from app.domains.payments.services import payment_service as pay_svc
from app.domains.payments.services.gateway_resolve import checkout_gateways_for_property
from app.domains.hotel.services import operations as ops


def _require_room_book_invite(db: Session, token: str):
    invite = get_invite(db, token.strip())
    if not invite or invite.invite_kind != "room_book":
        raise HTTPException(status_code=404, detail="Invite not found")
    if invite.status == "completed":
        raise HTTPException(status_code=409, detail="Booking already completed")
    if invite.status == "cancelled":
        raise HTTPException(status_code=400, detail="Invite cancelled")
    prop = ops.resolve_property_for_org(db, invite.organization_id, invite.property_external_id)
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
    return invite, prop


def list_invite_active_gateways(db: Session, settings: Settings, token: str):
    invite, prop = _require_room_book_invite(db, token)
    return checkout_gateways_for_property(db, settings, organization_id=invite.organization_id, property_row=prop)


def quote_invite_payment(
    db: Session,
    token: str,
    *,
    guests_count: int,
    check_in: str | None = None,
    check_out: str | None = None,
) -> dict[str, Any]:
    from app.domains.hotel.services.guest_invite_offer import locked_guests_count

    invite, prop = _require_room_book_invite(db, token)
    guests_count = locked_guests_count(invite, guests_count)
    total_inr, _room, nights = quote_invite_stay_total_inr(
        db, invite, guests_count=guests_count, check_in=check_in, check_out=check_out
    )
    paise = quote_invite_stay_paise(
        db, invite, guests_count=guests_count, check_in=check_in, check_out=check_out
    )
    ci = (check_in or invite.check_in.isoformat())[:10]
    co = (check_out or invite.check_out.isoformat())[:10]
    return {
        "amount_paise": paise,
        "amount_inr": total_inr,
        "currency": "INR",
        "property_id": prop.external_id,
        "guests_count": guests_count,
        "checkIn": ci,
        "checkOut": co,
        "nights": nights,
    }


def initiate_invite_checkout(
    db: Session,
    settings: Settings,
    token: str,
    *,
    guests_count: int,
    gateway_name: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    check_in: Optional[str] = None,
    check_out: Optional[str] = None,
) -> dict[str, Any]:
    invite, prop = _require_room_book_invite(db, token)
    ci = (check_in or invite.check_in.isoformat())[:10]
    co = (check_out or invite.check_out.isoformat())[:10]
    body = PaymentInitiateIn(
        order_id=invite.token,
        order_type="guest_invite_booking",
        property_id=prop.external_id,
        gateway_name=gateway_name,
        guests_count=guests_count,
        check_in=ci,
        check_out=co,
        idempotency_key=idempotency_key,
        notes={"guests_count": str(guests_count), "check_in": ci, "check_out": co},
    )
    out = pay_svc.initiate_payment(
        db, settings, organization_id=invite.organization_id, property_row=prop, body=body
    )
    return _checkout_response(out)


def verify_invite_checkout(
    db: Session,
    settings: Settings,
    token: str,
    *,
    transaction_id: uuid.UUID,
    gateway_order_id: str,
    gateway_payment_id: str,
    gateway_signature: str = "",
) -> dict[str, Any]:
    invite, _prop = _require_room_book_invite(db, token)
    txn = pay_svc.get_transaction_for_org(db, transaction_id, invite.organization_id)
    if txn.order_id != invite.token or txn.order_type != "guest_invite_booking":
        raise HTTPException(status_code=403, detail="Transaction does not belong to this invite")
    status = pay_svc.verify_payment(
        db,
        settings,
        txn,
        PaymentVerifyIn(
            gateway_order_id=gateway_order_id,
            gateway_payment_id=gateway_payment_id,
            gateway_signature=gateway_signature,
        ),
    )
    return {"verified": status.payment_status == "SUCCESS", "payment_status": status.payment_status}


def invite_payment_status(db: Session, token: str, transaction_id: uuid.UUID) -> dict[str, Any]:
    invite, _ = _require_room_book_invite(db, token)
    txn = pay_svc.get_transaction_for_org(db, transaction_id, invite.organization_id)
    if txn.order_id != invite.token:
        raise HTTPException(status_code=403, detail="Transaction does not belong to this invite")
    status = pay_svc.transaction_to_status(txn)
    return status.model_dump()


def find_verified_invite_payment(db: Session, token: str) -> Optional[PaymentTransaction]:
    invite = get_invite(db, token)
    if not invite:
        return None
    return db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.organization_id == invite.organization_id,
            PaymentTransaction.order_type == "guest_invite_booking",
            PaymentTransaction.order_id == token,
            PaymentTransaction.payment_status == "SUCCESS",
        )
    )


def _checkout_response(out: PaymentInitiateOut) -> dict[str, Any]:
    checkout = out.checkout or {}
    base = {
        "transaction_id": str(out.transaction_id),
        "internal_transaction_id": out.internal_transaction_id,
        "gateway_name": out.gateway_name,
        "payment_status": out.payment_status,
        "checkout": checkout,
    }
    if checkout.get("provider") == "razorpay":
        base.update(
            {
                "order_id": checkout.get("order_id"),
                "amount": checkout.get("amount"),
                "currency": checkout.get("currency"),
                "key_id": checkout.get("key_id"),
            }
        )
    return base
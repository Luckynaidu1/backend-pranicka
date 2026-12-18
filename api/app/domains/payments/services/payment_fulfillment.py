"""Apply verified SUCCESS payments to hotel / food business records."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models.hotel import HotelBooking, HotelPayment, HotelProperty, HotelReservation
from app.db.models.payments import PaymentTransaction
from app.domains.hotel.services import operations as ops
from app.domains.hotel.services.food_db import mark_checkout_payment_verified
from app.domains.hotel.services.guest_invite_db import get_invite
from app.domains.hotel.services.reservation_bills import try_send_reservation_confirmation_whatsapp


def _gateway_payment_id(txn: PaymentTransaction) -> str:
    return (txn.gateway_transaction_id or txn.gateway_order_id or txn.internal_transaction_id or "").strip()


def fulfill_payment_if_needed(db: Session, txn: PaymentTransaction) -> None:
    if txn.payment_status != "SUCCESS":
        return
    if txn.fulfilled_at is not None:
        return

    if txn.order_type == "food_checkout":
        payment_id = _gateway_payment_id(txn)
        ref = txn.gateway_response_reference if isinstance(txn.gateway_response_reference, dict) else {}
        order_id = str(ref.get("food_checkout", {}).get("razorpay_order_id") or txn.gateway_order_id or "")
        mark_checkout_payment_verified(
            db,
            session_id=txn.order_id,
            razorpay_order_id=order_id or None,
            razorpay_payment_id=payment_id or "gateway_paid",
        )
        txn.fulfilled_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(txn)
        return

    if txn.order_type == "hotel_reservation":
        if not txn.property_id:
            return
        prop = db.get(HotelProperty, txn.property_id)
        if not prop:
            return
        reservation = db.scalars(
            select(HotelReservation).where(
                HotelReservation.property_id == prop.id,
                HotelReservation.external_id == txn.order_id,
            )
        ).first()
        if not reservation:
            return
        existing_note = f"payment_txn:{txn.id}"
        dup = db.scalar(select(HotelPayment).where(HotelPayment.note == existing_note).limit(1))
        amount_inr = txn.amount / 100.0
        if not dup:
            leader = db.scalars(
                select(HotelBooking)
                .where(HotelBooking.reservation_id == reservation.id)
                .order_by(HotelBooking.external_id)
                .limit(1)
            ).first()
            if leader:
                ops.create_hotel_payment(
                    db,
                    prop,
                    {
                        "bookingId": leader.external_id,
                        "amount": amount_inr,
                        "method": txn.gateway_name or "online",
                        "paidAt": datetime.now(timezone.utc).date().isoformat(),
                        "note": existing_note,
                    },
                )
        paid = ops._money(reservation.advance_paid)
        reservation.advance_paid = str(round(paid + amount_inr, 2))
        reservation.pending_online_advance_paise = None
        reservation.payment_reference = txn.gateway_transaction_id or txn.internal_transaction_id
        txn.fulfilled_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(txn)
        allocations = list(
            db.scalars(
                select(HotelBooking)
                .where(HotelBooking.reservation_id == reservation.id)
                .order_by(HotelBooking.external_id)
            )
        )
        try_send_reservation_confirmation_whatsapp(get_settings(), db, prop, reservation, allocations)
        return

    if txn.order_type == "guest_invite_booking":
        invite = get_invite(db, txn.order_id)
        if invite and invite.status not in ("completed", "cancelled"):
            invite.status = "paid_awaiting_guest"
            db.commit()
        txn.fulfilled_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(txn)
        return

    if txn.order_type == "hotel_booking":
        if not txn.property_id:
            return
        prop = db.get(HotelProperty, txn.property_id)
        if not prop:
            return
        existing_note = f"payment_txn:{txn.id}"
        dup = db.scalar(select(HotelPayment).where(HotelPayment.note == existing_note).limit(1))
        if dup:
            txn.fulfilled_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(txn)
            return
        amount_inr = txn.amount / 100.0
        ops.create_hotel_payment(
            db,
            prop,
            {
                "bookingId": txn.order_id,
                "amount": amount_inr,
                "method": txn.gateway_name or "online",
                "paidAt": datetime.now(timezone.utc).date().isoformat(),
                "note": existing_note,
            },
        )
        txn.fulfilled_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(txn)